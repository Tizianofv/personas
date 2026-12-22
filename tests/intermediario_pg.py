#!/usr/bin/env python3
"""Intermediario TCP entre un programa y su base (o un servicio HTTP falso). Solo 127.0.0.1.
Uso: intermediario.py <puerto_escucha> <puerto_destino> <archivo_modo> <log>

El archivo de modo tiene una línea, que el banco cambia en la prueba:
  pasa                      reenvía todo (es el valor inicial)
  corte_medio|<patron>      un mensaje del cliente que contiene el patron NO se reenvía; se cortan las dos puntas
                            (la base ve el corte a mitad de la transacción). Vuelve a «pasa» al disparar.
  corte_tras_commit|<patron> el mensaje se reenvía; cuando la respuesta trae COMMIT, NO se reenvía al programa y se
                            corta su conexión (el programa no ve la confirmación). Vuelve a «pasa» al disparar.
  tarda|<segundos>          cada mensaje del cliente espera esos segundos antes de reenviarse (hasta cambiar el modo).
  rechaza                   cada conexión nueva se cierra al entrar (hasta cambiar el modo).
Cada disparo queda en el log. El modo se lee en cada mensaje, así que se puede cambiar en caliente.
"""
import socket
import sys
import threading
import time

ESC, DEST, MODO, LOG = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3], sys.argv[4]
ANFITRION = "127.0.0.1"


def modo():
    try:
        return open(MODO, encoding="utf-8").read().strip() or "pasa"
    except OSError:
        return "pasa"


def anotar(texto):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(time.strftime("%H:%M:%S ") + texto + "\n")


def volver_a_pasa():
    open(MODO, "w", encoding="utf-8").write("pasa\n")


def cerrar(*socks):
    for x in socks:
        for paso in (lambda: x.shutdown(socket.SHUT_RDWR), x.close):
            try:
                paso()
            except OSError:
                pass


def relay(c):
    if modo() == "rechaza":
        anotar("rechaza: conexion cerrada al entrar")
        cerrar(c)
        return
    try:
        s = socket.create_connection((ANFITRION, DEST), 10)
    except OSError as e:
        anotar(f"no conecta al destino: {e}")
        cerrar(c)
        return
    armado = threading.Event()

    def atras():
        try:
            while True:
                d = s.recv(65536)
                if not d:
                    break
                if armado.is_set() and b"COMMIT\x00" in d:
                    anotar("corte_tras_commit: el destino confirmo; la respuesta NO llega al programa")
                    break
                c.sendall(d)
        except OSError:
            pass
        finally:
            cerrar(c, s)

    threading.Thread(target=atras, daemon=True).start()
    try:
        while True:
            d = c.recv(65536)
            if not d:
                break
            partes = modo().split("|", 1)
            accion, arg = partes[0], (partes[1] if len(partes) > 1 else "")
            if accion == "corte_medio" and arg and arg.encode() in d:
                anotar(f"corte_medio: mensaje con «{arg}» NO reenviado; corto las dos puntas")
                volver_a_pasa()
                break
            if accion == "corte_tras_commit" and arg and arg.encode() in d:
                anotar(f"corte_tras_commit: armado con «{arg}»")
                volver_a_pasa()
                armado.set()
            if accion == "tarda" and arg:
                time.sleep(float(arg))
            s.sendall(d)
    except OSError:
        pass
    finally:
        cerrar(c, s)


def main():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((ANFITRION, ESC))
    srv.listen(64)
    anotar(f"intermediario listo en {ESC} -> {DEST}")
    while True:
        c, _ = srv.accept()
        threading.Thread(target=relay, args=(c,), daemon=True).start()


if __name__ == "__main__":
    main()
