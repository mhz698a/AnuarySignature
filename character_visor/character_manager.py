# domain_visor/character_manager.py

import os
import json
import datetime
from pathlib import Path

from engines.structure_paths import get_structure_file
from engines.dependent_directory_report import DependentDirectoryReportService

class CharacterManager:
    """
    Gestiona la carga dinámica y cacheada de perfiles/personajes.
    - Escanea directorios de años desde el primer año de la infraestructura hasta el año actual.
    - Valida carpetas de personajes que tengan exactamente 4 puntos y comas (';').
    - Crea y lee archivos JSON de personaje con el nombre __{name}__.json.
    - Guarda y consulta un archivo cache global en __structure__/characters_cache.json.
    """
    TRUST_CACHE = False  # Bandera constante en el código

    def __init__(self, base_path=None, cache_path=None, infrastructure_path=None):
        # Permitir sobreescribir rutas para testing
        self.base_path = Path(base_path) if base_path else Path("E:/_Internal")
        self.cache_path = Path(cache_path) if cache_path else get_structure_file("characters_cache.json")
        self.infrastructure_path = Path(infrastructure_path) if infrastructure_path else get_structure_file("infrastructure.json")
        self._cache = {}
        self.display_icon_field = "icon_path"
        self.load_cache_file()

    def get_first_infrastructure_year(self) -> int:
        """
        Lee infrastructure.json y retorna el año mínimo de inicio de los dominios.
        Si no se puede leer, retorna 1999 por defecto.
        """
        if not self.infrastructure_path.exists():
            return 1999
        try:
            with open(self.infrastructure_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            min_year = None
            for sd in data:
                for domain in sd.get("domains", []):
                    range_text = domain.get("range", "")
                    if "-" in range_text:
                        try:
                            start_year = int(range_text.split("-")[0])
                            if min_year is None or start_year < min_year:
                                min_year = start_year
                        except ValueError:
                            pass
            return min_year if min_year is not None else 1999
        except Exception:
            return 1999

    def load_cache_file(self):
        """Carga el archivo de caché si existe."""
        if self.cache_path.exists():
            try:
                with open(self.cache_path, "r", encoding="utf-8") as f:
                    self._cache = json.load(f)
            except Exception:
                self._cache = {}
        else:
            self._cache = {}

    def save_cache_file(self):
        """Guarda la caché actual al archivo JSON."""
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.cache_path, "w", encoding="utf-8") as f:
                json.dump(self._cache, f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"Error guardando caché de personajes: {e}")

    @staticmethod
    def _find_character_json_file(character_dir: Path, character_name: str = ""):
        """Localiza la credencial JSON existente dentro de la carpeta del personaje."""
        expected_json = character_dir / f"__{character_name}__.json" if character_name else None
        if expected_json and expected_json.is_file():
            return expected_json

        json_files = sorted(path for path in character_dir.glob("__*.json") if path.is_file())
        return json_files[0] if json_files else None

    @classmethod
    def _resolve_cached_json_path(cls, char_data: dict):
        """Resuelve character_json_path, migrando temporalmente cachés antiguas."""
        json_path_str = char_data.get("character_json_path", "")
        if json_path_str:
            json_path = Path(json_path_str)
            if json_path.is_file():
                return json_path

        # Compatibilidad con cachés antiguas que todavía guardan character_path.
        legacy_dir_str = char_data.get("character_path", "")
        if legacy_dir_str:
            legacy_dir = Path(legacy_dir_str)
            if legacy_dir.is_dir():
                return cls._find_character_json_file(legacy_dir, char_data.get("name", ""))

        return None

    def migrate_cached_characters(self):
        """Migra la caché antigua a rutas de credencial y elimina character_path."""
        dirty = False
        for year_str, characters in list(self._cache.items()):
            valid_characters = []
            for char_data in characters:
                json_path = self._resolve_cached_json_path(char_data)
                if json_path:
                    normalized_path = str(json_path.resolve())
                    if char_data.get("character_json_path") != normalized_path:
                        char_data["character_json_path"] = normalized_path
                        dirty = True
                    valid_characters.append(char_data)
                else:
                    dirty = True

                if "character_path" in char_data:
                    char_data.pop("character_path", None)
                    dirty = True

            if len(valid_characters) != len(characters):
                self._cache[year_str] = valid_characters
                dirty = True

        if dirty:
            self.save_cache_file()

    def _find_cached_character(
        self,
        year: int,
        name: str,
        alterego: str,
    ) -> dict | None:
        """Find a character's prior Structure cache entry before rebuilding a year."""
        candidates = self._cache.get(str(year), [])
        normalized_name = str(name or "").strip().casefold()
        normalized_alterego = str(alterego or "").strip().casefold()

        for cached_character in candidates:
            cached_name = str(cached_character.get("name", "")).strip().casefold()
            cached_alterego = str(cached_character.get("alterego", "")).strip().casefold()
            if (
                (normalized_name and cached_name == normalized_name)
                or (
                    normalized_alterego
                    and cached_alterego == normalized_alterego
                )
            ):
                return cached_character
        return None

    @staticmethod
    def _merge_cached_researched_colors(
        char_data: dict,
        cached_character: dict | None,
    ) -> bool:
        """Carry researched Structure colors into legacy credentials that lack them."""
        if not cached_character:
            return False

        changed = False
        for field_name in ("color_group", "secondary_color"):
            cached_value = str(cached_character.get(field_name) or "").strip()
            current_value = str(char_data.get(field_name) or "").strip()
            if cached_value and not current_value:
                char_data[field_name] = cached_value
                changed = True
        return changed

    @staticmethod
    def _credential_payload(char_data: dict) -> dict:
        """Construye el JSON persistido sin los metadatos incluidos en la carpeta."""
        credential_data = char_data.copy()
        for deprecated_field in ("position", "birthday", "age"):
            credential_data.pop(deprecated_field, None)
        credential_data.setdefault("secondary_color", "")
        credential_data.setdefault("icon_snd_path", "")
        return {"character_data": credential_data}

    @staticmethod
    def _find_first_image(character_dir: Path) -> str:
        image_extensions = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
        for sub_item in sorted(character_dir.iterdir()):
            if sub_item.is_file() and sub_item.suffix.lower() in image_extensions:
                return sub_item.name
        return ""

    def verify_cache_at_startup(self):
        """Migra la caché antigua y vuelve a indexar las credenciales disponibles."""
        self.migrate_cached_characters()
        self.scan_all_years()

    def scan_all_years(self, progress_callback=None, cancel_check=None):
        """
        Escanea las carpetas de años desde el primer año hasta el año actual.
        Filtra años futuros. Actualiza la caché con los personajes encontrados.
        """
        # Migrar las referencias antiguas antes de iniciar el escaneo.
        self.migrate_cached_characters()

        # 1. Comprobar si la ruta base existe. Si no, mostramos un mensaje por consola
        # pero permitimos que la caché de credenciales ya localizadas pueda seguir utilizándose.
        if not self.base_path.exists():
            print(f"Advertencia: La ruta base {self.base_path} no existe. No se cargarán nuevos personajes de disco.")
            return

        first_year = self.get_first_infrastructure_year()
        current_year = datetime.date.today().year

        updated_cache = {}
        created_credential_files = False

        total_years = max(1, current_year - first_year + 1)
        for year_index, year in enumerate(range(first_year, current_year + 1), start=1):
            if cancel_check and cancel_check():
                return
            album_prefix = f"{max(0, year - 2003):02d}"
            year_dir = self.base_path / str(year) / f"{album_prefix}. album"

            if not year_dir.exists():
                if progress_callback:
                    progress_callback(year_index, total_years, year)
                continue

            characters_list = []
            try:
                # Listar subcarpetas dentro de year_dir
                for item in year_dir.iterdir():
                    if cancel_check and cancel_check():
                        return
                    if item.is_dir():
                        folder_name = item.name
                        # Debe cumplir con tener el prefijo y contener exactamente 4 ';'
                        prefix_to_check = f"{album_prefix}. "
                        if not folder_name.startswith(prefix_to_check):
                            continue

                        rest = folder_name[len(prefix_to_check):]
                        if rest.count(";") != 4:
                            continue

                        # Separar los 5 componentes
                        parts = rest.split(";")
                        raw_pos, alterego, name, birthday, raw_age = parts

                        try:
                            position = int(raw_pos)
                            age = int(raw_age)
                            # Validar formato de birthday yyyy-mm-dd de forma básica
                            datetime.datetime.strptime(birthday, "%Y-%m-%d")
                        except ValueError:
                            # Si la posición, edad o la fecha no son válidas, descartamos
                            continue

                        cached_character = self._find_cached_character(
                            year,
                            name,
                            alterego,
                        )
                        target_json = item / f"__{name}__.json"
                        found_json_file = None
                        char_data = {}

                        # Buscar si existe el archivo con el nuevo nombre o algún archivo __*.json anterior
                        if target_json.exists():
                            found_json_file = target_json
                        else:
                            for sub_file in item.glob("__*.json"):
                                if sub_file.is_file():
                                    found_json_file = sub_file
                                    break

                        if found_json_file and found_json_file.exists():
                            try:
                                with open(found_json_file, "r", encoding="utf-8") as jf:
                                    loaded_data = json.load(jf)
                                    char_data = loaded_data.get("character_data", {})
                            except Exception:
                                pass

                        if char_data:
                            # Si la credencial histórica no tenía colores, conservar
                            # los valores investigados almacenados en Structure.
                            self._merge_cached_researched_colors(
                                char_data,
                                cached_character,
                            )
                            # Leer los metadatos estructurales desde el nombre de carpeta.
                            char_data["year"] = year
                            char_data["position"] = position
                            # Mantener los nombres editables de la credencial. La carpeta
                            # conserva su nombre histórico y solo aporta fallbacks iniciales.
                            if not char_data.get("name"):
                                char_data["name"] = name
                            if not char_data.get("alterego"):
                                char_data["alterego"] = alterego
                            char_data["birthday"] = birthday
                            char_data["age"] = age
                            # Conservar el archivo JSON que ya existe dentro de la carpeta.
                            credential_json_file = found_json_file or target_json
                            char_data.pop("character_path", None)
                            char_data["character_json_path"] = str(credential_json_file.resolve())

                            # Si la ruta de imagen guardada dejó de existir, recuperar una imagen local.
                            icon_path = str(char_data.get("icon_path", "")).strip()
                            if icon_path:
                                icon_file = Path(icon_path)
                                resolved_icon = icon_file if icon_file.is_absolute() else item / icon_file
                                if not resolved_icon.is_file():
                                    char_data["icon_path"] = self._find_first_image(item)
                            else:
                                char_data["icon_path"] = self._find_first_image(item)

                            char_data.setdefault("secondary_color", "")
                            char_data.setdefault("icon_snd_path", "")

                            # Guardar en el mismo archivo de credencial detectado.
                            if cancel_check and cancel_check():
                                return
                            try:
                                with open(credential_json_file, "w", encoding="utf-8") as jf:
                                    json.dump(self._credential_payload(char_data), jf, indent=4, ensure_ascii=False)
                            except Exception as e:
                                print(f"Error guardando JSON sincronizado en personaje: {e}")

                        else:
                            # Buscar la primera imagen disponible en la carpeta del personaje.
                            icon_path = self._find_first_image(item)

                            char_data = {
                                "year": year,
                                "position": position,
                                "name": name,
                                "alterego": alterego,
                                "birthday": birthday,
                                "age": age,
                                "icon_path": icon_path,
                                "icon_snd_path": "",
                                "background_path": "",
                                "type_underwear": [],
                                "short_masked_alterego": "",
                                "character_json_path": str(target_json.resolve()),
                                "color_group": "",
                                "secondary_color": "",
                                "profession_group": "",
                                "time_of_year": ""
                            }

                            # Aplicar colores de Structure cuando se crea una credencial nueva
                            # a partir de datos de carpeta.
                            self._merge_cached_researched_colors(
                                char_data,
                                cached_character,
                            )

                            # Guardar el JSON en la carpeta
                            if cancel_check and cancel_check():
                                return
                            try:
                                with open(target_json, "w", encoding="utf-8") as jf:
                                    json.dump(self._credential_payload(char_data), jf, indent=4, ensure_ascii=False)
                                created_credential_files = True
                            except Exception as e:
                                print(f"Error guardando JSON en personaje: {e}")

                        char_data.setdefault("secondary_color", "")
                        char_data.setdefault("icon_snd_path", "")

                        # Agregar a la lista para guardar en caché
                        characters_list.append(char_data)
            except Exception as e:
                print(f"Error procesando el año {year}: {e}")

            if characters_list:
                # Almacenar en caché ordenados por posición y luego por nombre alfabéticamente
                characters_list.sort(key=lambda c: (c.get("position", 0), c.get("name", "").lower()))
                # Limitar a un máximo de 6 perfiles por año (requisito profiles_row_item tiene capacidad de mostrar 6 perfiles)
                updated_cache[str(year)] = characters_list[:6]

            if progress_callback:
                progress_callback(year_index, total_years, year)

        # No reemplazar la caché si el cierre solicitó cancelar el escaneo.
        if cancel_check and cancel_check():
            return

        # Actualizar la caché en memoria y guardarla en el archivo
        self._cache.update(updated_cache)
        self.save_cache_file()

        if created_credential_files:
            try:
                DependentDirectoryReportService(
                    self.base_path,
                    get_structure_file("dependent_directory_report.json"),
                ).generate_or_update()
            except Exception as error:
                print(
                    "No se pudo actualizar el reporte de la unidad dependiente "
                    f"después de crear credenciales: {error}"
                )


    def refresh_character_from_credential(
        self,
        credential_path: str | Path,
        credential_payload: dict | None = None,
    ) -> dict:
        """Refresh one cached character without scanning the dependent drive."""
        json_path = Path(credential_path).expanduser().resolve(strict=True)
        folder = json_path.parent
        album_dir = folder.parent
        year_dir = album_dir.parent
        if not year_dir.name.isdigit() or len(year_dir.name) != 4:
            raise ValueError("La credencial no está dentro de una carpeta de año válida.")

        year = int(year_dir.name)
        prefix = f"{max(0, year - 2003):02d}"
        if album_dir.name != f"{prefix}. album":
            raise ValueError("La credencial no está dentro de la carpeta album del año.")
        prefix_to_check = f"{prefix}. "
        if not folder.name.startswith(prefix_to_check):
            raise ValueError("La carpeta no cumple el prefijo de personaje esperado.")

        folder_parts = folder.name[len(prefix_to_check):].split(";")
        if len(folder_parts) != 5:
            raise ValueError("La carpeta de personaje no contiene los cinco campos esperados.")

        try:
            position = int(folder_parts[0])
            folder_alterego = folder_parts[1]
            folder_name = folder_parts[2]
            birthday = folder_parts[3]
            age = int(folder_parts[4])
            datetime.datetime.strptime(birthday, "%Y-%m-%d")
        except (TypeError, ValueError) as error:
            raise ValueError("Los metadatos de la carpeta de personaje no son válidos.") from error

        if credential_payload is None:
            credential_payload = json.loads(json_path.read_text(encoding="utf-8"))
        if (
            not isinstance(credential_payload, dict)
            or not isinstance(credential_payload.get("character_data"), dict)
        ):
            raise ValueError("El JSON no contiene el objeto character_data esperado.")

        refreshed = dict(credential_payload["character_data"])
        refreshed["year"] = year
        refreshed["position"] = position
        refreshed["birthday"] = birthday
        refreshed["age"] = age
        refreshed["name"] = str(refreshed.get("name") or folder_name)
        refreshed["alterego"] = str(refreshed.get("alterego") or folder_alterego)
        refreshed["character_json_path"] = str(json_path)
        refreshed.pop("character_path", None)
        refreshed.setdefault("secondary_color", "")
        refreshed.setdefault("icon_snd_path", "")

        year_key = str(year)
        year_characters = list(self._cache.get(year_key, []))
        normalized_path = os.path.normcase(os.path.abspath(str(json_path)))
        match_index = None
        for index, cached in enumerate(year_characters):
            cached_path = str(cached.get("character_json_path") or "")
            cached_key = (
                os.path.normcase(os.path.abspath(cached_path))
                if cached_path else ""
            )
            if cached_key == normalized_path:
                match_index = index
                break
            same_identity = (
                str(cached.get("name") or "").strip().casefold()
                == str(refreshed.get("name") or "").strip().casefold()
                and str(cached.get("alterego") or "").strip().casefold()
                == str(refreshed.get("alterego") or "").strip().casefold()
            )
            if same_identity:
                match_index = index
                break

        if match_index is not None:
            previous = dict(year_characters[match_index])
            previous.update(refreshed)
            refreshed = previous
            year_characters[match_index] = refreshed
            year_characters.sort(
                key=lambda item: (
                    item.get("position", 0),
                    str(item.get("name", "")).lower(),
                )
            )
            self._cache[year_key] = year_characters[:6]
            self.save_cache_file()
        elif len(year_characters) < 6:
            year_characters.append(refreshed)
            year_characters.sort(
                key=lambda item: (
                    item.get("position", 0),
                    str(item.get("name", "")).lower(),
                )
            )
            self._cache[year_key] = year_characters[:6]
            self.save_cache_file()

        return refreshed

    def get_characters_for_year(self, year: int) -> list:
        """
        Retorna la lista de personajes (hasta 6) para un año determinado usando la caché.
        """
        return self._cache.get(str(year), [])
