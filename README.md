# Tulio Music

Reproductor de música híbrido para Windows que combina reproducción de archivos locales, streaming en línea, descarga para modo sin conexión y letras sincronizadas en tiempo real.

## Características principales

* **Reproducción híbrida:** Reproduce música directamente desde internet o desde tu biblioteca local en formatos `.mp3`, `.m4a`, `.wav`, `.ogg`, `.flac`, `.aac` y `.opus`.
* **Búsqueda y exploración en línea:** Catálogo organizado por categorías (*Para ti*, *Éxitos*, *Latino*, *Pop*, *Urbano*, *Rock*, *Electrónica*) y buscador en tiempo real sin bloquear la interfaz gráfica.
* **Descarga offline:** Permite guardar canciones en `Música\TulioMusic` e integrarlas automáticamente en la base de datos local para escucharlas sin internet.
* **Gestión de biblioteca:** Importación de archivos individuales o carpetas completas con lectura de metadatos, detección de duplicados, historial de más escuchadas, favoritos y playlists personalizadas.
* **Letras sincronizadas:** Soporte para archivos locales `.lrc`/`.txt`, etiquetas incrustadas y consulta automática en línea mediante LRCLIB con seguimiento en tiempo real.
* **Controles completos:** Cola de reproducción, modo aleatorio (*shuffle*), repetición (lista o pista única), barra de progreso interactiva y control de volumen.

## Arquitectura y tecnologías

| Componente | Tecnología | Función en el sistema |
| :--- | :--- | :--- |
| **Interfaz gráfica** | Python + Tkinter | Ventana principal, vistas dinámicas, barra inferior y renderizado asíncrono. |
| **Extracción online** | `yt-dlp` | Búsqueda de metadatos en JSON y obtención de flujos de solo audio (`bestaudio`). |
| **Decodificación** | `PyAV` (FFmpeg) | Transcodificación de contenedores `.m4a`/`.webm` a PCM (`WAV` 44.1 kHz) en RAM. |
| **Motor de audio** | `Pygame Mixer` + WinMM MCI | Reproducción de sonido, pausas, búsqueda por segundo y control de volumen. |
| **Persistencia** | `SQLite3` + `Mutagen` | Almacenamiento local de biblioteca, playlists, historial y lectura de etiquetas ID3. |
| **Empaquetado** | PyInstaller + Inno Setup | Compilación a ejecutable independiente (`.exe`) e instalador para Windows. |

## Instalación para usuarios (Windows 10 / 11)

1. Ve a la sección [**Releases**](https://github.com/juliofigue3645s-debug/tulio-music/releases) de este repositorio.
2. Descarga el archivo **`TulioMusic_Setup_v1.0.0.exe`** desde el apartado **Assets**.
3. Ejecuta el instalador y sigue los pasos en pantalla.
4. *(Opcional)* Si Windows Defender **SmartScreen** muestra una advertencia por ser una aplicación independiente, haz clic en **Más información** y luego en **Ejecutar de todas formas**.

## Ejecución desde el código fuente

Si deseas ejecutar o modificar el proyecto en un entorno de desarrollo con Python 3.10 o superior:

```bash
# 1. Clonar el repositorio
git clone [https://github.com/juliofigue3645s-debug/tulio-music.git](https://github.com/juliofigue3645s-debug/tulio-music.git)
cd tulio-music

# 2. Instalar dependencias
pip install pygame av yt-dlp certifi mutagen

# 3. Iniciar la aplicación
python main.py
````
<img width="1917" height="982" alt="image" src="https://github.com/user-attachments/assets/797c7e8d-7c47-4e2f-99da-1ee429e4efce" />
