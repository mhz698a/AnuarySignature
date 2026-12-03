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
