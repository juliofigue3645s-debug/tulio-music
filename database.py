import os
import sqlite3
import tempfile
import threading


class BaseDatos:
    def __init__(self, ruta_bd):
        try:
            carpeta = os.path.dirname(os.path.abspath(ruta_bd))
            if carpeta:
                os.makedirs(carpeta, exist_ok=True)
        except OSError:
            base_local = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
            carpeta = os.path.join(base_local, "TulioMusic")
            os.makedirs(carpeta, exist_ok=True)
            ruta_bd = os.path.join(carpeta, os.path.basename(ruta_bd) or "musica.db")

        self.ruta_bd = ruta_bd
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(ruta_bd, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        with self._lock:
            self.conn.execute("PRAGMA foreign_keys = ON")
        self._crear_tablas()

    def _crear_tablas(self):
        with self._lock:
            self.conn.executescript("""
                CREATE TABLE IF NOT EXISTS canciones (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    titulo TEXT NOT NULL,
                    artista TEXT NOT NULL,
                    ruta TEXT UNIQUE NOT NULL,
                    duracion REAL DEFAULT 0,
                    favorita INTEGER DEFAULT 0,
                    veces_reproducida INTEGER DEFAULT 0,
                    letra TEXT DEFAULT '',
                    origen TEXT DEFAULT 'local',
                    fuente_id TEXT DEFAULT '',
                    guardada INTEGER DEFAULT 1
                );

                CREATE TABLE IF NOT EXISTS playlists (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nombre TEXT UNIQUE NOT NULL
                );

                CREATE TABLE IF NOT EXISTS playlist_canciones (
                    playlist_id INTEGER NOT NULL,
                    cancion_id INTEGER NOT NULL,
                    PRIMARY KEY (playlist_id, cancion_id),
                    FOREIGN KEY (playlist_id) REFERENCES playlists(id) ON DELETE CASCADE,
                    FOREIGN KEY (cancion_id) REFERENCES canciones(id) ON DELETE CASCADE
                );
            """)

            cols = [r["name"] for r in self.conn.execute("PRAGMA table_info(canciones)").fetchall()]
            if "letra" not in cols:
                self.conn.execute("ALTER TABLE canciones ADD COLUMN letra TEXT DEFAULT ''")
            if "origen" not in cols:
                self.conn.execute("ALTER TABLE canciones ADD COLUMN origen TEXT DEFAULT 'local'")
            if "fuente_id" not in cols:
                self.conn.execute("ALTER TABLE canciones ADD COLUMN fuente_id TEXT DEFAULT ''")
            if "guardada" not in cols:
                self.conn.execute("ALTER TABLE canciones ADD COLUMN guardada INTEGER DEFAULT 1")
                self.conn.execute("""
                    UPDATE canciones SET guardada = 0
                    WHERE origen = 'online' AND favorita = 0
                      AND id NOT IN (SELECT cancion_id FROM playlist_canciones)
                """)

            self.conn.commit()

    def agregar_cancion(self, titulo, artista, ruta, duracion=0.0, origen="local", fuente_id="", guardada=1):
        ruta_norm = ruta if str(ruta).startswith("online://") else os.path.normpath(ruta)
        with self._lock:
            try:
                cur = self.conn.execute(
                    """
                    INSERT OR IGNORE INTO canciones (titulo, artista, ruta, duracion, origen, fuente_id, guardada)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (titulo, artista, ruta_norm, duracion, origen, fuente_id or "", int(guardada))
                )
                self.conn.commit()
                return cur.rowcount > 0
            except sqlite3.Error:
                return False

    def asegurar_cancion_online(self, titulo, artista, fuente_id, duracion=0.0, guardada=0):
        with self._lock:
            row = self.conn.execute(
                "SELECT id, guardada FROM canciones WHERE fuente_id = ? AND fuente_id != ''",
                (fuente_id,)
            ).fetchone()
            if row:
                if guardada and not row["guardada"]:
                    self.conn.execute("UPDATE canciones SET guardada = 1 WHERE id = ?", (row["id"],))
                    self.conn.commit()
                return row["id"]

            ruta_virtual = f"online://{fuente_id}"
            self.agregar_cancion(
                titulo=titulo,
                artista=artista or "Artista desconocido",
                ruta=ruta_virtual,
                duracion=duracion,
                origen="online",
                fuente_id=fuente_id,
                guardada=guardada
            )
            return self.obtener_id_por_ruta(ruta_virtual)

    def convertir_a_local(self, cid, ruta_local, duracion=None, origen_nuevo="descargada"):
        ruta_norm = os.path.normpath(ruta_local)
        with self._lock:
            existente = self.obtener_id_por_ruta(ruta_norm)
            if existente and existente != cid:
                self.conn.execute("UPDATE canciones SET guardada = 1 WHERE id = ?", (existente,))
                self.conn.commit()
                return existente

            if duracion and duracion > 0:
                self.conn.execute(
                    "UPDATE canciones SET ruta = ?, origen = ?, duracion = ?, guardada = 1 WHERE id = ?",
                    (ruta_norm, origen_nuevo, duracion, cid)
                )
            else:
                self.conn.execute(
                    "UPDATE canciones SET ruta = ?, origen = ?, guardada = 1 WHERE id = ?",
                    (ruta_norm, origen_nuevo, cid)
                )
            self.conn.commit()
            return cid

    def actualizar_duracion(self, cid, duracion):
        with self._lock:
            try:
                self.conn.execute("UPDATE canciones SET duracion = ? WHERE id = ?", (duracion, cid))
                self.conn.commit()
            except sqlite3.Error:
                pass

    def guardar_letra(self, cid, letra):
        with self._lock:
            self.conn.execute(
                "UPDATE canciones SET letra = ? WHERE id = ?",
                (letra or "", cid)
            )
            self.conn.commit()

    def actualizar_cancion(self, cid, titulo, artista):
        with self._lock:
            self.conn.execute(
                "UPDATE canciones SET titulo = ?, artista = ? WHERE id = ?",
                (titulo.strip(), artista.strip() or "Artista desconocido", cid)
            )
            self.conn.commit()

    def obtener_id_por_ruta(self, ruta):
        ruta_norm = ruta if str(ruta).startswith("online://") else os.path.normpath(ruta)
        with self._lock:
            row = self.conn.execute("SELECT id FROM canciones WHERE ruta = ?", (ruta_norm,)).fetchone()
            return row["id"] if row else None

    def cancion(self, cid):
        with self._lock:
            row = self.conn.execute("SELECT * FROM canciones WHERE id = ?", (cid,)).fetchone()
            return dict(row) if row else None

    def artistas_frecuentes(self, limite=3):
        with self._lock:
            rows = self.conn.execute(
                """
                SELECT artista, SUM(veces_reproducida) AS total
                FROM canciones
                WHERE veces_reproducida > 0
                  AND artista != ''
                  AND LOWER(artista) != 'artista desconocido'
                GROUP BY LOWER(artista)
                ORDER BY total DESC
                LIMIT ?
                """,
                (limite,)
            ).fetchall()
            return [r["artista"] for r in rows]

    def listar(self, modo="guardadas", playlist_id=None, texto=""):
        with self._lock:
            if modo == "favoritas":
                rows = self.conn.execute(
                    "SELECT * FROM canciones WHERE favorita = 1 ORDER BY titulo COLLATE NOCASE ASC"
                ).fetchall()
            elif modo == "descargadas":
                rows = self.conn.execute(
                    "SELECT * FROM canciones WHERE origen = 'descargada' ORDER BY titulo COLLATE NOCASE ASC"
                ).fetchall()
            elif modo == "locales":
                rows = self.conn.execute(
                    "SELECT * FROM canciones WHERE origen = 'local' ORDER BY titulo COLLATE NOCASE ASC"
                ).fetchall()
            elif modo == "top":
                rows = self.conn.execute(
                    "SELECT * FROM canciones WHERE veces_reproducida > 0 ORDER BY veces_reproducida DESC, titulo COLLATE NOCASE ASC LIMIT 25"
                ).fetchall()
            elif modo == "buscar":
                patron = f"%{texto.strip()}%"
                rows = self.conn.execute(
                    """
                    SELECT * FROM canciones
                    WHERE (guardada = 1 OR favorita = 1 OR origen IN ('local', 'descargada'))
                      AND (titulo LIKE ? OR artista LIKE ?)
                    ORDER BY titulo COLLATE NOCASE ASC
                    """,
                    (patron, patron)
                ).fetchall()
            elif modo == "playlist" and playlist_id is not None:
                rows = self.conn.execute(
                    """
                    SELECT c.* FROM canciones c
                    JOIN playlist_canciones pc ON c.id = pc.cancion_id
                    WHERE pc.playlist_id = ?
                    ORDER BY pc.rowid ASC
                    """,
                    (playlist_id,)
                ).fetchall()
            else:
                rows = self.conn.execute(
                    """
                    SELECT * FROM canciones
                    WHERE guardada = 1 OR favorita = 1 OR origen IN ('local', 'descargada')
                    ORDER BY titulo COLLATE NOCASE ASC
                    """
                ).fetchall()
            return [dict(r) for r in rows]

    def alternar_favorita(self, cid):
        with self._lock:
            self.conn.execute(
                """
                UPDATE canciones
                SET favorita = CASE WHEN favorita = 1 THEN 0 ELSE 1 END,
                    guardada = CASE WHEN favorita = 0 THEN 1 ELSE guardada END
                WHERE id = ?
                """,
                (cid,)
            )
            self.conn.commit()

    def contar_favoritas(self):
        with self._lock:
            row = self.conn.execute("SELECT COUNT(*) AS total FROM canciones WHERE favorita = 1").fetchone()
            return row["total"] if row else 0

    def registrar_reproduccion(self, cid):
        with self._lock:
            self.conn.execute(
                "UPDATE canciones SET veces_reproducida = veces_reproducida + 1 WHERE id = ?",
                (cid,)
            )
            self.conn.commit()

    def eliminar_cancion(self, cid):
        with self._lock:
            self.conn.execute("DELETE FROM playlist_canciones WHERE cancion_id = ?", (cid,))
            self.conn.execute("DELETE FROM canciones WHERE id = ?", (cid,))
            self.conn.commit()

    def playlists(self):
        with self._lock:
            rows = self.conn.execute(
                """
                SELECT p.id, p.nombre, COUNT(pc.cancion_id) AS total
                FROM playlists p
                LEFT JOIN playlist_canciones pc ON p.id = pc.playlist_id
                GROUP BY p.id
                ORDER BY p.nombre COLLATE NOCASE ASC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def crear_playlist(self, nombre):
        with self._lock:
            try:
                cur = self.conn.execute("INSERT INTO playlists (nombre) VALUES (?)", (nombre,))
                self.conn.commit()
                return cur.lastrowid
            except sqlite3.IntegrityError:
                return None

    def eliminar_playlist(self, pid):
        with self._lock:
            self.conn.execute("DELETE FROM playlist_canciones WHERE playlist_id = ?", (pid,))
            self.conn.execute("DELETE FROM playlists WHERE id = ?", (pid,))
            self.conn.commit()

    def agregar_a_playlist(self, pid, cid):
        with self._lock:
            self.conn.execute(
                "INSERT OR IGNORE INTO playlist_canciones (playlist_id, cancion_id) VALUES (?, ?)",
                (pid, cid)
            )
            self.conn.execute("UPDATE canciones SET guardada = 1 WHERE id = ?", (cid,))
            self.conn.commit()

    def quitar_de_playlist(self, pid, cid):
        with self._lock:
            self.conn.execute(
                "DELETE FROM playlist_canciones WHERE playlist_id = ? AND cancion_id = ?",
                (pid, cid)
            )
            self.conn.commit()

    def cerrar(self):
        with self._lock:
            self.conn.commit()
            self.conn.close()