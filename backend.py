"""
Tulio Music - Lógica de reproducción, streaming online, descargas y letras.
"""
import ctypes
import io
import json
import os
import random
import re
import shutil
import sqlite3
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
import urllib.request


def obtener_directorio_seguro(tipo="datos"):
    """
    Devuelve una ruta en AppData Local o Temp con permisos de escritura
    garantizados, evitando carpetas protegidas por Windows Defender y OneDrive.
    """
    base_appdata = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()

    if tipo == "descargas":
        rutas_candidatas = [
            os.path.join(base_appdata, "TulioMusic", "Descargas"),
            os.path.join(tempfile.gettempdir(), "TulioMusic", "Descargas"),
        ]
    elif tipo == "cache":
        rutas_candidatas = [
            os.path.join(base_appdata, "TulioMusic", "Cache"),
            os.path.join(tempfile.gettempdir(), "TulioMusic", "Cache"),
        ]
    else:  # "datos" (base de datos SQLite y configuración)
        rutas_candidatas = [
            os.path.join(base_appdata, "TulioMusic"),
            os.path.join(tempfile.gettempdir(), "TulioMusic"),
        ]

    for ruta in rutas_candidatas:
        try:
            os.makedirs(ruta, exist_ok=True)
            archivo_prueba = os.path.join(ruta, ".write_test")
            with open(archivo_prueba, "w", encoding="utf-8") as f:
                f.write("ok")
            os.remove(archivo_prueba)
            return ruta
        except OSError:
            continue

    return tempfile.gettempdir()


if sys.stdin is None:
    sys.stdin = open(os.devnull, "r", encoding="utf-8")
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

# Evita errores de manejadores inválidos en subprocesos de yt-dlp dentro de --noconsole
if sys.platform == "win32" and getattr(sys, "frozen", False):
    _orig_popen = subprocess.Popen

    class _SafePopen(_orig_popen):
        def __init__(self, args, **kwargs):
            if kwargs.get("stdin") is None:
                kwargs["stdin"] = subprocess.DEVNULL
            if kwargs.get("stdout") is None:
                kwargs["stdout"] = subprocess.DEVNULL
            if kwargs.get("stderr") is None:
                kwargs["stderr"] = subprocess.DEVNULL
            kwargs["creationflags"] = kwargs.get("creationflags", 0) | 0x08000000
            super().__init__(args, **kwargs)

    subprocess.Popen = _SafePopen

import pygame
import database as _db_mod

try:
    import av
except ImportError:
    av = None

try:
    import certifi
    os.environ["SSL_CERT_FILE"] = certifi.where()
    os.environ["REQUESTS_CA_BUNDLE"] = certifi.where()
except ImportError:
    certifi = None

try:
    import mutagen
except ImportError:
    mutagen = None


FEEDS_INICIO = [
    ("para_ti", "Para ti"),
    ("exitos", "Éxitos"),
    ("latino", "Latino"),
    ("pop", "Pop"),
    ("urbano", "Urbano"),
    ("rock", "Rock"),
    ("electronica", "Electrónica"),
    ("top_local", "Más escuchadas"),
]

QUERIES_FEED = {
    "para_ti": "exitos musicales populares oficial",
    "exitos": "top hits mundiales musica oficial",
    "latino": "musica latina exitos oficiales",
    "pop": "pop hits oficiales",
    "urbano": "reggaeton urbano exitos oficiales",
    "rock": "rock hits clasicos y modernos",
    "electronica": "electronic dance music hits",
}

EXTENSIONES_AUDIO = (".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac", ".wma", ".opus", ".webm")

RE_LIMPIAR_TITULO = re.compile(
    r"\s*[\(\[]"
    r"(?:official\s*(?:music\s*)?video|video\s*oficial|official\s*audio|audio\s*oficial|"
    r"lyric\s*video|lyrics|letra|hd|4k|visualizer|en\s*vivo|live)"
    r"[\)\]]",
    re.I,
)

RE_ANSI = re.compile(r"\x1b\[[0-9;]*m")


class _LoggerSilencioso:
    def debug(self, msg):
        pass

    def warning(self, msg):
        pass

    def error(self, msg):
        pass


def _instanciar_bd(ruta_bd):
    db_cls = (
        getattr(_db_mod, "BaseDatos", None)
        or getattr(_db_mod, "Database", None)
        or getattr(_db_mod, "MusicaDB", None)
    )
    if db_cls is None:
        for nombre in dir(_db_mod):
            obj = getattr(_db_mod, nombre)
            if isinstance(obj, type) and hasattr(obj, "listar"):
                db_cls = obj
                break
    if db_cls is None:
        raise ImportError("No se encontró la clase de base de datos en database.py")
    return db_cls(ruta_bd)


class LogicaReproductor:
    def __init__(self, ruta_bd, on_track_change=None, on_loading=None):
        self.ruta_bd = ruta_bd
        self.db = _instanciar_bd(ruta_bd)
        self.on_track_change = on_track_change
        self.on_loading = on_loading

        if not pygame.mixer.get_init():
            try:
                pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=4096)
            except Exception:
                pygame.mixer.init()

        self.cache_dir = obtener_directorio_seguro("cache")
        self.downloads_dir = obtener_directorio_seguro("descargas")

        self.actual = None
        self.cola = []
        self.cola_pos = 0
        self.pausado = False
        self.shuffle = False
        self.repeat = 0  # 0: desactivado, 1: repetir lista, 2: repetir canción
        self.volumen = 0.85
        self.silencio = False

        self.t_play = 0.0
        self.offset_seg = 0.0
        self._motor = None
        self._audio_buffer = None
        self._cargando_online = False
        self._preparando = False
        self._load_token = 0
        self._feed_cache = {}
        self.aplicar_volumen()

    # ------------------------------------------------------------
    #  NOTIFICACIONES, LOGS Y VOLUMEN
    # ------------------------------------------------------------
    def _notificar_cambio(self):
        if callable(self.on_track_change):
            self.on_track_change()

    def _notificar_carga(self, mensaje):
        if callable(self.on_loading):
            self.on_loading(mensaje)

    def _registrar_error(self, contexto, exc):
        try:
            ruta_log = os.path.join(os.path.dirname(os.path.abspath(self.ruta_bd)), "tulio_error.log")
            with open(ruta_log, "a", encoding="utf-8") as f:
                f.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] {contexto}: {exc}\n")
                f.write(traceback.format_exc() + "\n")
        except Exception:
            pass

    def aplicar_volumen(self):
        vol = 0.0 if self.silencio else max(0.0, min(1.0, float(self.volumen)))
        try:
            pygame.mixer.music.set_volume(vol)
        except Exception:
            pass
        if self._motor == "mci":
            self._mci(f"setaudio tuliomusic volume to {int(vol * 1000)}")

    # ------------------------------------------------------------
    #  BASE DE DATOS E IMPORTACIÓN LOCAL
    # ------------------------------------------------------------
    def _columnas_canciones(self, conn):
        cur = conn.execute("PRAGMA table_info(canciones)")
        return {row[1] for row in cur.fetchall()}

    def asegurar_en_bd(self, item, guardada=0):
        if not item:
            return None

        conn = getattr(self.db, "conn", None)
        cerrar_conn = False
        if conn is None:
            conn = sqlite3.connect(self.ruta_bd)
            cerrar_conn = True

        try:
            cols = self._columnas_canciones(conn)
            cid = item.get("id")
            fid = (item.get("fuente_id") or "").strip()
            ruta = (item.get("ruta") or "").strip()

            existente = None
            if cid is not None:
                cur = conn.execute("SELECT id FROM canciones WHERE id = ?", (cid,))
                existente = cur.fetchone()
            if existente is None and fid and "fuente_id" in cols:
                cur = conn.execute("SELECT id FROM canciones WHERE fuente_id = ?", (fid,))
                existente = cur.fetchone()
            if existente is None and ruta and "ruta" in cols:
                cur = conn.execute("SELECT id FROM canciones WHERE ruta = ?", (ruta,))
                existente = cur.fetchone()

            if existente is not None:
                reg_id = existente[0]
                if guardada and "guardada" in cols:
                    conn.execute("UPDATE canciones SET guardada = 1 WHERE id = ?", (reg_id,))
                    conn.commit()
                item["id"] = reg_id
                return reg_id

            ruta_bd_val = ruta if ruta else (f"online://{fid}" if fid else None)
            datos = {
                "titulo": (item.get("titulo") or "Sin título").strip(),
                "artista": (item.get("artista") or "Artista desconocido").strip(),
                "duracion": float(item.get("duracion") or 0.0),
                "ruta": ruta_bd_val,
                "origen": item.get("origen") or ("online" if fid else "local"),
                "fuente_id": fid,
                "favorita": int(item.get("favorita") or 0),
                "veces_reproducida": int(item.get("veces_reproducida") or 0),
                "letra": item.get("letra") or "",
                "guardada": int(guardada),
            }
            filtrados = {k: v for k, v in datos.items() if k in cols}
            nombres_col = ", ".join(filtrados.keys())
            placeholders = ", ".join(["?"] * len(filtrados))
            cur = conn.execute(
                f"INSERT INTO canciones ({nombres_col}) VALUES ({placeholders})",
                list(filtrados.values()),
            )
            conn.commit()
            nuevo_id = cur.lastrowid
            item["id"] = nuevo_id
            return nuevo_id
        finally:
            if cerrar_conn:
                conn.close()

    def _leer_metadatos_local(self, ruta):
        nombre_base = os.path.splitext(os.path.basename(ruta))[0]
        if " - " in nombre_base:
            partes = nombre_base.split(" - ", 1)
            artista, titulo = partes[0].strip(), partes[1].strip()
        else:
            artista, titulo = "Artista desconocido", nombre_base.strip()

        duracion = 0.0
        letra = ""

        if mutagen is not None:
            try:
                audio = mutagen.File(ruta, easy=True)
                if audio is not None:
                    if getattr(audio, "info", None) and getattr(audio.info, "length", None):
                        duracion = float(audio.info.length)
                    if audio.tags:
                        if "title" in audio.tags and audio.tags["title"]:
                            titulo = str(audio.tags["title"][0]).strip() or titulo
                        if "artist" in audio.tags and audio.tags["artist"]:
                            artista = str(audio.tags["artist"][0]).strip() or artista
                raw = mutagen.File(ruta)
                if raw is not None and raw.tags:
                    for k, v in raw.tags.items():
                        if str(k).startswith("USLT") or str(k).upper() == "LYRICS":
                            letra = str(v[0] if isinstance(v, list) else v).strip()
                            break
            except Exception:
                pass

        if duracion <= 0 and av is not None:
            try:
                with av.open(ruta) as cont:
                    if cont.duration:
                        duracion = float(cont.duration / av.time_base)
            except Exception:
                pass

        return titulo, artista, duracion, letra

    def importar(self, rutas):
        agregadas = 0
        for r in rutas:
            if not r or not os.path.isfile(r):
                continue
            if not r.lower().endswith(EXTENSIONES_AUDIO):
                continue
            ruta_abs = os.path.abspath(r)
            if self.db.obtener_id_por_ruta(ruta_abs):
                continue

            titulo, artista, duracion, letra = self._leer_metadatos_local(ruta_abs)
            item = {
                "titulo": titulo,
                "artista": artista,
                "duracion": duracion,
                "ruta": ruta_abs,
                "origen": "local",
                "fuente_id": "",
                "favorita": 0,
                "veces_reproducida": 0,
                "letra": letra,
            }
            cid = self.asegurar_en_bd(item, guardada=1)
            if cid:
                agregadas += 1
        return agregadas

    # ------------------------------------------------------------
    #  BÚSQUEDA ONLINE, FEEDS DE INICIO Y DESCARGAS
    # ------------------------------------------------------------
    def _limpiar_titulo_online(self, raw_titulo, canal):
        limpio = RE_LIMPIAR_TITULO.sub("", raw_titulo or "").strip()
        canal_limpio = re.sub(r"\s*-\s*Topic$", "", canal or "", flags=re.I).strip()
        if " - " in limpio:
            art, tit = limpio.split(" - ", 1)
            return tit.strip(), (art.strip() or canal_limpio or "Artista")
        return limpio or "Sin título", (canal_limpio or "Artista")

    def _buscar_ytdlp(self, consulta, limite=22):
        import yt_dlp

        opciones = {
            "quiet": True,
            "no_warnings": True,
            "logger": _LoggerSilencioso(),
            "nocheckcertificate": True,
            "cachedir": False,
            "extract_flat": True,
            "skip_download": True,
            "noplaylist": True,
        }
        resultados = []
        vistos = set()

        with yt_dlp.YoutubeDL(opciones) as ydl:
            info = ydl.extract_info(f"ytsearch{limite}:{consulta}", download=False)
            entradas = (info or {}).get("entries") or []
            for ent in entradas:
                if not ent:
                    continue
                vid = (ent.get("id") or "").strip()
                if not vid or vid in vistos:
                    continue
                vistos.add(vid)
                dur = float(ent.get("duration") or 0.0)
                if dur > 900:
                    continue
                raw_t = ent.get("title") or ""
                canal = ent.get("uploader") or ent.get("channel") or ""
                titulo, artista = self._limpiar_titulo_online(raw_t, canal)
                resultados.append({
                    "id": None,
                    "titulo": titulo,
                    "artista": artista,
                    "duracion": dur,
                    "ruta": "",
                    "origen": "online",
                    "fuente_id": vid,
                    "favorita": 0,
                    "veces_reproducida": 0,
                    "letra": "",
                })
        return resultados

    def obtener_feed_inicio(self, categoria, callback, forzar=False):
        if not forzar and categoria in self._feed_cache:
            callback(list(self._feed_cache[categoria]), "")
            return

        def _worker():
            try:
                query = QUERIES_FEED.get(categoria, QUERIES_FEED["para_ti"])
                items = self._buscar_ytdlp(query, limite=22)
                self._feed_cache[categoria] = list(items)
                callback(items, "")
            except ImportError:
                callback([], "Falta instalar yt-dlp para cargar música online")
            except Exception as exc:
                self._registrar_error("obtener_feed_inicio", exc)
                msg = RE_ANSI.sub("", str(exc))[:60]
                callback([], f"No se pudo cargar el inicio: {msg}")

        threading.Thread(target=_worker, daemon=True).start()

    def buscar_online(self, query, callback):
        def _worker():
            try:
                items = self._buscar_ytdlp(query, limite=25)
                callback(items, "")
            except ImportError:
                callback([], "Falta instalar yt-dlp para buscar en internet")
            except Exception as exc:
                self._registrar_error("buscar_online", exc)
                msg = RE_ANSI.sub("", str(exc))[:60]
                callback([], f"Error al buscar: {msg}")

        threading.Thread(target=_worker, daemon=True).start()

    def _buscar_en_cache(self, fid):
        if not fid:
            return None
        for ext in (".m4a", ".mp3", ".webm", ".opus", ".ogg", ".wav"):
            candidato = os.path.join(self.cache_dir, f"{fid}{ext}")
            if os.path.isfile(candidato) and os.path.getsize(candidato) > 4096:
                return candidato
        return None

    def _limpiar_cache_si_excede(self, max_mb=350):
        try:
            archivos = []
            total_bytes = 0
            for nom in os.listdir(self.cache_dir):
                ruta = os.path.join(self.cache_dir, nom)
                if os.path.isfile(ruta):
                    st = os.stat(ruta)
                    total_bytes += st.st_size
                    archivos.append((st.st_atime, st.st_size, ruta))
            limite = max_mb * 1024 * 1024
            if total_bytes <= limite:
                return
            archivos.sort(key=lambda x: x[0])
            for _, tam, ruta in archivos:
                if total_bytes <= limite * 0.75:
                    break
                try:
                    os.remove(ruta)
                    total_bytes -= tam
                except Exception:
                    pass
        except Exception:
            pass

    def _limpiar_parciales(self, carpeta, nombre_base):
        try:
            for nom in os.listdir(carpeta):
                if nom.startswith(f"{nombre_base}.") and nom.endswith(".part"):
                    os.remove(os.path.join(carpeta, nom))
        except Exception:
            pass

    def _descargar_audio_ytdlp(self, fid, carpeta, nombre_base, cancel_check=None, on_progreso=None):
        import yt_dlp

        os.makedirs(carpeta, exist_ok=True)
        plantilla = os.path.join(carpeta, f"{nombre_base}.%(ext)s")
        url = f"https://www.youtube.com/watch?v={fid}"

        estrategias = [
            {},
            {
                "format": "bestaudio/best",
                "extractor_args": {
                    "youtube": {
                        "player_client": ["tv", "web_safari", "mweb"],
                    }
                },
            },
        ]

        ultimo_error = None
        for idx_est, extra_opts in enumerate(estrategias):
            if callable(cancel_check) and cancel_check():
                raise RuntimeError("Descarga cancelada")

            self._limpiar_parciales(carpeta, nombre_base)
            archivo_final = [None]

            def _hook(d):
                if callable(cancel_check) and cancel_check():
                    raise RuntimeError("Descarga cancelada")
                estado = d.get("status")
                if estado == "downloading" and callable(on_progreso):
                    total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                    desc = d.get("downloaded_bytes") or 0
                    if total > 0:
                        pct = min(99, int((desc * 100) / total))
                        on_progreso(pct)
                elif estado == "finished":
                    archivo_final[0] = d.get("filename")
                    if callable(on_progreso):
                        on_progreso(100)

            opciones = {
                "format": "bestaudio[ext=m4a]/bestaudio[ext=mp3]/bestaudio/best",
                "outtmpl": plantilla,
                "quiet": True,
                "no_warnings": True,
                "logger": _LoggerSilencioso(),
                "nocheckcertificate": True,
                "cachedir": False,
                "noplaylist": True,
                "overwrites": True,
                "progress_hooks": [_hook],
            }
            opciones.update(extra_opts)

            try:
                with yt_dlp.YoutubeDL(opciones) as ydl:
                    info = ydl.extract_info(url, download=True)
                    if not archivo_final[0] and info:
                        archivo_final[0] = ydl.prepare_filename(info)

                if archivo_final[0] and os.path.isfile(archivo_final[0]):
                    return archivo_final[0]

                for nom in os.listdir(carpeta):
                    if nom.startswith(f"{nombre_base}.") and not nom.endswith(".part"):
                        ruta = os.path.join(carpeta, nom)
                        if os.path.isfile(ruta):
                            return ruta
            except Exception as exc:
                ultimo_error = exc
                if callable(cancel_check) and cancel_check():
                    raise
                if idx_est == 0 and ("403" in str(exc) or "Forbidden" in str(exc)):
                    continue
                raise

        if ultimo_error is not None:
            raise ultimo_error
        return None

    def _sanitizar_nombre_archivo(self, texto):
        limpio = re.sub(r'[\\/*?:"<>|]+', "", texto or "").strip()
        return limpio[:110] or "cancion"

    def descargar_permanente(self, item, callback):
        def _worker():
            fid = (item.get("fuente_id") or "").strip()
            if not fid:
                callback(False, "Esta pista no tiene identificador online", None)
                return

            try:
                import yt_dlp  # noqa: F401
            except ImportError:
                callback(False, "Falta instalar yt-dlp para descargar", None)
                return

            nombre_limpio = self._sanitizar_nombre_archivo(
                f"{item.get('artista', 'Artista')} - {item.get('titulo', 'Canción')}"
            )
            en_cache = self._buscar_en_cache(fid)
            ruta_destino = None

            try:
                if en_cache and os.path.isfile(en_cache):
                    ext = os.path.splitext(en_cache)[1] or ".m4a"
                    ruta_destino = os.path.join(self.downloads_dir, f"{nombre_limpio}{ext}")
                    shutil.copy2(en_cache, ruta_destino)
                else:
                    ruta_destino = self._descargar_audio_ytdlp(fid, self.downloads_dir, nombre_limpio)

                if not ruta_destino or not os.path.isfile(ruta_destino):
                    callback(False, "No se pudo completar la descarga", None)
                    return

                item_desc = dict(item)
                item_desc["origen"] = "descargada"
                item_desc["ruta"] = os.path.abspath(ruta_destino)
                cid = self.asegurar_en_bd(item_desc, guardada=1)

                conn = getattr(self.db, "conn", None)
                cerrar = False
                if conn is None:
                    conn = sqlite3.connect(self.ruta_bd)
                    cerrar = True
                try:
                    cols = self._columnas_canciones(conn)
                    updates = ["ruta = ?", "origen = 'descargada'"]
                    params = [os.path.abspath(ruta_destino)]
                    if "guardada" in cols:
                        updates.append("guardada = 1")
                    params.append(cid)
                    conn.execute(f"UPDATE canciones SET {', '.join(updates)} WHERE id = ?", params)
                    conn.commit()
                finally:
                    if cerrar:
                        conn.close()

                callback(True, f"Descargada offline: {item['titulo']}", cid)
            except Exception as exc:
                self._registrar_error("descargar_permanente", exc)
                msg = RE_ANSI.sub("", str(exc))[:65]
                callback(False, f"Error al descargar: {msg}", None)

        threading.Thread(target=_worker, daemon=True).start()

    # ------------------------------------------------------------
    #  LETRAS LOCALES Y ONLINE (LRCLIB)
    # ------------------------------------------------------------
    def _leer_archivo_texto(self, ruta):
        for enc in ("utf-8-sig", "utf-8", "latin-1"):
            try:
                with open(ruta, "r", encoding=enc) as f:
                    return f.read().strip()
            except Exception:
                continue
        return ""

    def obtener_letra_local(self, cid):
        c = self.db.cancion(cid)
        if not c:
            return ""
        letra_bd = (c.get("letra") or "").strip()
        if letra_bd:
            return letra_bd

        ruta = c.get("ruta") or ""
        if ruta and os.path.isfile(ruta):
            base = os.path.splitext(ruta)[0]
            for ext in (".lrc", ".txt"):
                if os.path.isfile(base + ext):
                    txt = self._leer_archivo_texto(base + ext)
                    if txt:
                        self.db.guardar_letra(cid, txt)
                        return txt
        return ""

    def buscar_letra_online(self, cancion, callback):
        def _worker():
            cid = cancion.get("id")
            titulo = (cancion.get("titulo") or "").strip()
            artista = (cancion.get("artista") or "").strip()
            duracion = float(cancion.get("duracion") or 0.0)

            ctx = ssl.create_default_context(cafile=certifi.where()) if certifi else ssl.create_default_context()
            headers = {"User-Agent": "TulioMusic/1.0"}
            letra_final = ""

            try:
                params = {"track_name": titulo, "artist_name": artista}
                if duracion > 0:
                    params["duration"] = int(round(duracion))
                url_get = "https://lrclib.net/api/get?" + urllib.parse.urlencode(params)
                req = urllib.request.Request(url_get, headers=headers)
                with urllib.request.urlopen(req, timeout=8, context=ctx) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    letra_final = (data.get("syncedLyrics") or data.get("plainLyrics") or "").strip()
            except Exception:
                pass

            if not letra_final:
                try:
                    q = f"{titulo} {artista}".strip()
                    url_search = "https://lrclib.net/api/search?" + urllib.parse.urlencode({"q": q})
                    req = urllib.request.Request(url_search, headers=headers)
                    with urllib.request.urlopen(req, timeout=8, context=ctx) as resp:
                        lista = json.loads(resp.read().decode("utf-8"))
                        if isinstance(lista, list) and lista:
                            mejor = next((x for x in lista if x.get("syncedLyrics")), lista[0])
                            letra_final = (mejor.get("syncedLyrics") or mejor.get("plainLyrics") or "").strip()
                except Exception:
                    pass

            callback(cid, letra_final)

        threading.Thread(target=_worker, daemon=True).start()

    # ------------------------------------------------------------
    #  DECODIFICACIÓN Y MOTORES DE AUDIO (PYGAME / PYAV / MCI)
    # ------------------------------------------------------------
    def _mci(self, comando):
        if sys.platform != "win32":
            return -1, ""
        buf = ctypes.create_unicode_buffer(255)
        err = ctypes.windll.winmm.mciSendStringW(comando, buf, 254, 0)
        return err, buf.value

    def _reproducir_mci(self, ruta_archivo, ext_real="m4a", start_ms=0):
        if sys.platform != "win32":
            return False, 0.0
        self._mci("close tuliomusic")
        tipo = "mpegvideo"
        err, _ = self._mci(f'open "{ruta_archivo}" type {tipo} alias tuliomusic')
        if err != 0:
            return False, 0.0
        self._mci("set tuliomusic time format milliseconds")
        _, dur_str = self._mci("status tuliomusic length")
        dur_seg = (float(dur_str) / 1000.0) if dur_str.strip().isdigit() else 0.0
        vol = 0 if self.silencio else int(max(0.0, min(1.0, self.volumen)) * 1000)
        self._mci(f"setaudio tuliomusic volume to {vol}")
        cmd_play = f"play tuliomusic from {int(start_ms)}" if start_ms > 0 else "play tuliomusic"
        err_p, _ = self._mci(cmd_play)
        if err_p != 0:
            self._mci("close tuliomusic")
            return False, 0.0
        self._motor = "mci"
        return True, dur_seg

    def _detener_motores(self):
        try:
            pygame.mixer.music.stop()
            if hasattr(pygame.mixer.music, "unload"):
                pygame.mixer.music.unload()
        except Exception:
            pass
        if self._motor == "mci":
            self._mci("close tuliomusic")
        if self._audio_buffer is not None:
            try:
                self._audio_buffer.close()
            except Exception:
                pass
            self._audio_buffer = None
        self._motor = None

    def _detectar_formato_real(self, ruta_archivo):
        try:
            with open(ruta_archivo, "rb") as f:
                cab = f.read(16)
            if cab.startswith(b"ID3") or (len(cab) >= 2 and cab[0] == 0xFF and (cab[1] & 0xE0) == 0xE0):
                return "mp3"
            if cab.startswith(b"OggS"):
                return "ogg"
            if cab.startswith(b"fLaC"):
                return "flac"
            if cab.startswith(b"RIFF") and cab[8:12] == b"WAVE":
                return "wav"
            if len(cab) >= 8 and cab[4:8] == b"ftyp":
                return "m4a"
            if cab.startswith(b"\x1a\x45\xdf\xa3"):
                return "webm"
        except Exception:
            pass
        return os.path.splitext(ruta_archivo)[1].lstrip(".").lower()

    def _extraer_mp3_sin_id3(self, ruta_archivo):
        try:
            with open(ruta_archivo, "rb") as f:
                data = f.read()
            if data.startswith(b"ID3") and len(data) > 10:
                tam = (
                    ((data[6] & 0x7F) << 21)
                    | ((data[7] & 0x7F) << 14)
                    | ((data[8] & 0x7F) << 7)
                    | (data[9] & 0x7F)
                )
                inicio = 10 + tam
                if inicio < len(data):
                    return io.BytesIO(data[inicio:])
        except Exception:
            pass
        return None

    def _decodificar_con_pyav(self, ruta_archivo):
        if av is None:
            return None, 0.0
        try:
            pcm_chunks = []
            sample_rate = 44100
            channels = 2
            bytes_por_muestra = channels * 2
            resampler = av.AudioResampler(format="s16", layout="stereo", rate=sample_rate)

            with av.open(ruta_archivo) as container:
                stream = next((s for s in container.streams if s.type == "audio"), None)
                if stream is None:
                    return None, 0.0
                for frame in container.decode(stream):
                    for of in resampler.resample(frame):
                        n_bytes = of.samples * bytes_por_muestra
                        if n_bytes > 0:
                            pcm_chunks.append(bytes(of.planes[0])[:n_bytes])

                for of in resampler.resample(None):
                    n_bytes = of.samples * bytes_por_muestra
                    if n_bytes > 0:
                        pcm_chunks.append(bytes(of.planes[0])[:n_bytes])

            pcm_data = b"".join(pcm_chunks)
            if not pcm_data:
                return None, 0.0

            dur_seg = len(pcm_data) / float(sample_rate * bytes_por_muestra)
            byte_rate = sample_rate * bytes_por_muestra
            block_align = bytes_por_muestra
            data_size = len(pcm_data)

            wav_buf = io.BytesIO()
            wav_buf.write(b"RIFF")
            wav_buf.write(struct.pack("<I", 36 + data_size))
            wav_buf.write(b"WAVE")
            wav_buf.write(b"fmt ")
            wav_buf.write(struct.pack("<IHHIIHH", 16, 1, channels, sample_rate, byte_rate, block_align, 16))
            wav_buf.write(b"data")
            wav_buf.write(struct.pack("<I", data_size))
            wav_buf.write(pcm_data)
            wav_buf.seek(0)
            return wav_buf, dur_seg
        except Exception as exc:
            self._registrar_error("_decodificar_con_pyav", exc)
            return None, 0.0

    def _reproducir_archivo_fisico(self, c, ruta_archivo, token=None):
        if token is not None and token != self._load_token:
            return False, ""

        if not os.path.isfile(ruta_archivo):
            if token is None or token == self._load_token:
                self._preparando = False
            return False, f"No se encontró el archivo: {os.path.basename(ruta_archivo)}"

        self._detener_motores()
        fmt_real = self._detectar_formato_real(ruta_archivo)
        cargado = False
        dur_detectada = 0.0

        if fmt_real == "mp3":
            try:
                pygame.mixer.music.load(ruta_archivo)
                self._motor = "pygame"
                self.aplicar_volumen()
                pygame.mixer.music.play()
                cargado = True
            except pygame.error:
                buf = self._extraer_mp3_sin_id3(ruta_archivo)
                if buf is not None:
                    try:
                        self._audio_buffer = buf
                        pygame.mixer.music.load(self._audio_buffer, namehint="mp3")
                        self._motor = "pygame"
                        self.aplicar_volumen()
                        pygame.mixer.music.play()
                        cargado = True
                    except pygame.error:
                        self._detener_motores()

        if not cargado:
            buf_wav, dur_av = self._decodificar_con_pyav(ruta_archivo)
            if token is not None and token != self._load_token:
                if buf_wav is not None:
                    buf_wav.close()
                return False, ""
            if buf_wav is not None:
                try:
                    self._audio_buffer = buf_wav
                    pygame.mixer.music.load(self._audio_buffer, namehint="wav")
                    self._motor = "pygame"
                    self.aplicar_volumen()
                    pygame.mixer.music.play()
                    cargado = True
                    dur_detectada = dur_av
                except Exception:
                    self._detener_motores()

        if not cargado and fmt_real in ("ogg", "flac", "wav"):
            try:
                self._audio_buffer = open(ruta_archivo, "rb")
                pygame.mixer.music.load(self._audio_buffer, namehint=fmt_real)
                self._motor = "pygame"
                self.aplicar_volumen()
                pygame.mixer.music.play()
                cargado = True
            except Exception:
                self._detener_motores()

        if not cargado:
            ext_mci = fmt_real if fmt_real in ("m4a", "aac") else "m4a"
            ok_mci, dur_mci = self._reproducir_mci(ruta_archivo, ext_real=ext_mci, start_ms=0)
            if ok_mci:
                cargado = True
                dur_detectada = dur_mci

        if not cargado:
            if token is None or token == self._load_token:
                self._preparando = False
            return False, f"No se pudo decodificar este archivo ({fmt_real.upper()})"

        if token is not None and token != self._load_token:
            self._detener_motores()
            return False, ""

        cid = c["id"]
        if c.get("duracion", 0.0) <= 0 and dur_detectada > 0:
            c["duracion"] = dur_detectada
            self.db.actualizar_duracion(cid, dur_detectada)

        self.actual = c
        self.pausado = False
        self.offset_seg = 0.0
        self.t_play = time.monotonic() * 1000.0
        self._preparando = False
        self.db.registrar_reproduccion(cid)
        self._notificar_cambio()
        return True, ""

    def _cargar_y_reproducir(self, cid):
        c = self.db.cancion(cid)
        if not c:
            self._preparando = False
            return False, "No se encontró la canción en la base de datos"

        self._load_token += 1
        token_actual = self._load_token
        self._preparando = True
        self.t_play = time.monotonic() * 1000.0

        usar_streaming = (c.get("origen") == "online")
        if c.get("origen") == "descargada" and not os.path.isfile(c.get("ruta", "")) and c.get("fuente_id"):
            usar_streaming = True

        if usar_streaming:
            fid = c.get("fuente_id", "")
            en_cache = self._buscar_en_cache(fid)
            if en_cache:
                self._cargando_online = False
                self._notificar_carga("")
                ok, err = self._reproducir_archivo_fisico(c, en_cache, token=token_actual)
                if ok:
                    return True, ""
                try:
                    os.remove(en_cache)
                except Exception:
                    pass
                self._preparando = True

            self._detener_motores()
            self._cargando_online = True
            self._notificar_carga(f"Cargando '{c['titulo']}'... 0%")

            def _worker_online():
                try:
                    import yt_dlp  # noqa: F401
                except ImportError:
                    if token_actual == self._load_token:
                        self._cargando_online = False
                        self._preparando = False
                        self.actual = None
                        self._notificar_cambio()
                        self._notificar_carga("Falta instalar yt-dlp (pip install yt-dlp)")
                    return

                cancelar = lambda: token_actual != self._load_token
                ultimo_pct = [-1]

                def _progreso(pct):
                    if cancelar():
                        return
                    if pct - ultimo_pct[0] >= 15 or pct >= 95:
                        ultimo_pct[0] = pct
                        self._notificar_carga(f"Cargando '{c['titulo']}'... {pct}%")

                error_detalle = ""
                try:
                    ruta_cache = self._descargar_audio_ytdlp(
                        fid, self.cache_dir, fid,
                        cancel_check=cancelar,
                        on_progreso=_progreso
                    )
                    self._limpiar_cache_si_excede(max_mb=350)
                except Exception as exc:
                    ruta_cache = None
                    self._registrar_error("_worker_online", exc)
                    limpio = RE_ANSI.sub("", str(exc))
                    lineas = [l.strip() for l in limpio.splitlines() if l.strip()]
                    error_detalle = lineas[-1] if lineas else ""

                if cancelar():
                    return

                self._cargando_online = False
                if ruta_cache and os.path.isfile(ruta_cache):
                    self._notificar_carga("")
                    ok, err = self._reproducir_archivo_fisico(c, ruta_cache, token=token_actual)
                    if not ok and token_actual == self._load_token:
                        self._preparando = False
                        self.actual = None
                        self._notificar_cambio()
                        if err:
                            self._notificar_carga(err)
                elif token_actual == self._load_token:
                    self._preparando = False
                    self.actual = None
                    self._notificar_cambio()
                    msg = f"Error: {error_detalle[:75]}" if error_detalle else "No se pudo reproducir el audio online"
                    self._notificar_carga(msg)

            threading.Thread(target=_worker_online, daemon=True).start()
            return True, ""

        self._cargando_online = False
        self._notificar_carga("")
        ok, err = self._reproducir_archivo_fisico(c, c["ruta"], token=token_actual)
        if not ok:
            self._preparando = False
            self.actual = None
            self._notificar_cambio()
        return ok, err

    # ------------------------------------------------------------
    #  CONTROLES DE COLA, TIEMPO Y ESTADO
    # ------------------------------------------------------------
    def reproducir_cola(self, lista, idx=0):
        if not lista:
            return False, "La lista está vacía"

        ids = []
        for item in lista:
            cid = self.asegurar_en_bd(item, guardada=0)
            if cid is not None:
                ids.append(cid)

        if not ids:
            return False, "No se pudo preparar la lista de reproducción"

        self.cola = ids
        self.cola_pos = max(0, min(idx, len(self.cola) - 1))
        return self._cargar_y_reproducir(self.cola[self.cola_pos])

    def siguiente(self, auto=False):
        if not self.cola:
            return
        if auto and (self._cargando_online or self._preparando):
            return

        if auto and self.repeat == 2:
            self._cargar_y_reproducir(self.cola[self.cola_pos])
            return

        if self.shuffle and len(self.cola) > 1:
            candidatos = [i for i in range(len(self.cola)) if i != self.cola_pos]
            self.cola_pos = random.choice(candidatos)
            self._cargar_y_reproducir(self.cola[self.cola_pos])
            return

        siguiente_pos = self.cola_pos + 1
        if siguiente_pos >= len(self.cola):
            if self.repeat == 1 or not auto:
                siguiente_pos = 0
            else:
                self.detener()
                return

        self.cola_pos = siguiente_pos
        self._cargar_y_reproducir(self.cola[self.cola_pos])

    def anterior(self):
        if not self.cola:
            return
        if self.actual and self.transcurrido() > 3.0:
            self._cargar_y_reproducir(self.cola[self.cola_pos])
            return
        self.cola_pos = (self.cola_pos - 1) % len(self.cola)
        self._cargar_y_reproducir(self.cola[self.cola_pos])

    def alternar_pausa(self):
        if not self.actual:
            return
        if self.pausado:
            self.t_play = time.monotonic() * 1000.0
            if self._motor == "mci":
                self._mci("resume tuliomusic")
            else:
                pygame.mixer.music.unpause()
            self.pausado = False
        else:
            self.offset_seg = self.transcurrido()
            if self._motor == "mci":
                self._mci("pause tuliomusic")
            else:
                pygame.mixer.music.pause()
            self.pausado = True

    def detener(self):
        self._load_token += 1
        self._cargando_online = False
        self._preparando = False
        self._detener_motores()
        self.actual = None
        self.pausado = False
        self.offset_seg = 0.0
        self.t_play = 0.0
        self._notificar_cambio()

    def transcurrido(self):
        if not self.actual:
            return 0.0
        dur = float(self.actual.get("duracion") or 0.0)
        if self.pausado:
            pos = self.offset_seg
        else:
            pos = self.offset_seg + max(0.0, (time.monotonic() * 1000.0 - self.t_play) / 1000.0)
        return min(pos, dur) if dur > 0 else pos

    def buscar_pos(self, seg):
        if not self.actual or self._cargando_online or self._preparando:
            return
        dur = float(self.actual.get("duracion") or 0.0)
        seg = max(0.0, min(float(seg), dur if dur > 0 else float(seg)))

        if self._motor == "mci":
            self._mci(f"seek tuliomusic to {int(seg * 1000)}")
            if not self.pausado:
                self._mci("play tuliomusic")
        elif self._motor == "pygame":
            try:
                pygame.mixer.music.play(start=seg)
                if self.pausado:
                    pygame.mixer.music.pause()
            except Exception:
                return

        self.offset_seg = seg
        self.t_play = time.monotonic() * 1000.0

    def esta_ocupado(self):
        if self._cargando_online or self._preparando:
            return True
        if self._motor == "mci":
            err, estado = self._mci("status tuliomusic mode")
            return err == 0 and estado.strip().lower() in ("playing", "paused")
        return pygame.mixer.music.get_busy()