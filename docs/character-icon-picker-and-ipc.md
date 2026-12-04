# Selector visual de iconos e integración local

## Flujo

1. CatchEtude ofrece la acción **Cambiar icono del personaje (mover imagen)** en el menú contextual de una carpeta de personaje válida.
2. La imagen seleccionada se mueve a la carpeta canónica que suministra los iconos. En clasificaciones con iconos heredados, el destino es la carpeta del personaje de la clasificación primaria.
3. CatchEtude actualiza character_data.icon_path con la ruta relativa del archivo dentro de esa carpeta. La escritura del JSON es atómica.
4. El movimiento se incorpora al historial de deshacer junto con el icon_path previo. Deshacer devuelve el archivo a su ubicación original y restaura el valor anterior del JSON.
5. CatchEtude refresca la miniatura visible y envía una notificación local a AnuarySignature.
6. AnuarySignature valida la ruta y el JSON, actualiza el personaje en memoria, invalida las cachés gráficas, vuelve a dibujar la escena y respalda la credencial y la imagen mediante CharacterCredentialBackupService.

## IPC

- Transporte: QLocalSocket / QLocalServer.
- Nombre local: AnuarySignatureCharacterServer.
- Codificación: UTF-8.
- Trama: un objeto JSON terminado en salto de línea; una respuesta JSON termina también en salto de línea.
- Comando: refresh_character.

Ejemplo de solicitud:

    {"cmd":"refresh_character","operation_id":"<id>","credential_path":"E:/_Internal/2025/22. album/22. 01;alias;Demo;2000-01-01;24/__Demo__.json","icon_path":"portrait.png","folder_name":"22. 01;alias;Demo;2000-01-01;24","year":2025}

AnuarySignature inicia el endpoint después de finalizar su indexación inicial. Una respuesta exitosa confirma tanto la actualización del visor como el respaldo local en Structure. Una respuesta con retryable: true conserva la notificación para reintentar.

## Cola local

Las notificaciones pendientes se guardan atómicamente en:

    %APPDATA%\CatchEtude\anuarysignature_pending_icon_updates.json

CatchEtude reintenta cada 20 segundos mientras haya eventos pendientes. Una notificación solo se elimina cuando AnuarySignature confirma el respaldo o la rechaza por un error permanente. Los errores de respaldo recuperables permanecen en cola.

## Deshacer y sincronización

El historial guarda el archivo de origen, el destino, el JSON modificado y el valor anterior de icon_path. Al deshacer, CatchEtude restaura el JSON y envía otra notificación para que AnuarySignature refleje y respalde el estado restaurado.

Ninguna parte de este flujo realiza git commit, push ni sincronización remota automática de Structure. Los cambios permanecen locales y sujetos al flujo habitual de revisión y publicación.


## Orden de la cuadrícula

La galería muestra primero las carpetas y después los archivos de imagen. Dentro de cada grupo usa el orden lógico de nombres de Windows Explorer: la comparación no distingue mayúsculas y trata los bloques numéricos como números, por lo que Imagen 2 aparece antes que Imagen 10.

En Windows se utiliza StrCmpLogicalW de Shlwapi; en otros entornos se aplica una comparación natural equivalente. Primero se insertan en la cuadrícula todos los nombres y sus posiciones definitivas, ya ordenados como en Windows Explorer. Después comienza la decodificación de miniaturas en segundo plano: cada miniatura reemplaza el icono provisional de su propia celda, sin insertar, reordenar ni desplazar los elementos que ya aparecieron. Así la estructura visual se muestra de inmediato y las miniaturas se completan progresivamente, incluso cuando una imagen tarda más que las siguientes. Los archivos que no puedan decodificarse se retiran de la cuadrícula en vez de quedar como opciones de selección inválidas.


## Progreso de carga

Mientras se prepara la cuadrícula, el estado del selector muestra el avance en formato `[cargados/total] Leyendo únicamente esta carpeta…`. Las carpetas cuentan al insertarse y las imágenes cuando termina su miniatura (o se descartan si no pueden leerse). Al finalizar, el estado vuelve al conteo de elementos visibles que ya mostraba la galería.

Para evitar bloqueos con carpetas grandes, la enumeración y la decodificación permanecen en workers. La cuadrícula se construye en lotes de hasta 24 elementos por ciclo del event loop y las miniaturas se aplican en lotes de hasta 4. El worker espera a que la interfaz procese cada lote antes de enviar más imágenes; esto limita la cola pendiente y permite que el event loop atienda repintado e interacción durante toda la carga.
