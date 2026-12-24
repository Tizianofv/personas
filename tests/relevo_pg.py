# -*- coding: utf-8 -*-
"""El relevo TCP que corta la conexión al Postgres de prueba (lo usan las pruebas de cortes)."""
import socket
import threading

import pg_prueba


class Relevo:
    """Relevo TCP hacia el Postgres de prueba. `modo`: `antes` = corta al ver el COMMIT sin pasarlo; `despues` = pasa el COMMIT y
    corta sin devolver la respuesta; `update` = corta al ver el UPDATE; `ciego` = como `antes` y ya no acepta más conexiones."""

    def __init__(self, modo):
        import urllib.parse
        d = urllib.parse.urlsplit(pg_prueba.url())
        self.destino = (d.hostname, d.port)
        self.url = "postgresql://%s@127.0.0.1:{}%s?sslmode=disable&gssencmode=disable&connect_timeout=5" % (d.username, d.path)
        self.modo, self.cortes = modo, 0
        self.escucha = socket.socket()
        self.escucha.bind(("127.0.0.1", 0))
        self.escucha.listen(16)
        self.url = self.url.format(self.escucha.getsockname()[1])
        threading.Thread(target=self._aceptar, daemon=True).start()

    def _aceptar(self):
        while True:
            try:
                cliente, _ = self.escucha.accept()
            except OSError:
                return
            if self.modo == "ciego" and self.cortes:
                cliente.close()
                continue
            servidor = socket.create_connection(self.destino)
            estado = {"tragar": False}
            threading.Thread(target=self._subir, args=(cliente, servidor, estado), daemon=True).start()
            threading.Thread(target=self._bajar, args=(cliente, servidor, estado), daemon=True).start()

    def _subir(self, cliente, servidor, estado):
        marca = b"UPDATE " if self.modo == "update" else b"COMMIT\x00"
        try:
            while True:
                trozo = cliente.recv(65536)
                if not trozo:
                    break
                if marca in trozo and not self.cortes:
                    self.cortes += 1
                    if self.modo == "despues":
                        estado["tragar"] = True
                        servidor.sendall(trozo)
                        continue
                    break
                servidor.sendall(trozo)
        except OSError:
            pass
        self._cerrar(cliente, servidor)

    def _bajar(self, cliente, servidor, estado):
        try:
            while True:
                trozo = servidor.recv(65536)
                if not trozo or estado["tragar"]:
                    break
                cliente.sendall(trozo)
        except OSError:
            pass
        self._cerrar(cliente, servidor)

    @staticmethod
    def _cerrar(*socks):
        for s in socks:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            s.close()

    def parar(self):
        self.escucha.close()
