"""Varios jugadores a la vez: cada uno tiene su dispositivo DSU, su perfil y su motor.

Cada jugador es independiente (su hilo, su socket, sus salidas virtuales). Lo único
compartido es el orden en que se crean los controles virtuales: Windows le da a cada
control Xbox el primer número XInput libre, así que el Jugador 1 debe crearse antes
que el Jugador 2 para que el juego los vea en ese orden.
"""
import copy
import time

from app.i18n import L

from .motor import Motor

MAX_JUGADORES = 2
CONF_DEFAULT = {"ip": "", "puerto": 26760, "recientes": [], "perfil_por_defecto": None,
                "conectar_al_abrir": False}


def nombre(indice):
    return L(f"Jugador {indice + 1}", f"Player {indice + 1}")


def conf_jugador(ajustes, indice):
    """Ajustes de conexión del jugador `indice`.

    El Jugador 1 usa las claves de siempre de ajustes.json (así los archivos viejos
    siguen sirviendo); los demás van en `ajustes["jugador2"]`, `["jugador3"]`, …
    Devuelve el dict vivo: modificarlo modifica `ajustes`.
    """
    if indice == 0:
        return ajustes
    c = ajustes.get(f"jugador{indice + 1}")
    if not isinstance(c, dict):
        c = ajustes[f"jugador{indice + 1}"] = {}
    for k, v in CONF_DEFAULT.items():
        c.setdefault(k, list(v) if isinstance(v, list) else v)
    return c


def confs(ajustes, n=MAX_JUGADORES):
    return [conf_jugador(ajustes, i) for i in range(n)]


def puerto_dsu(perfil, indice):
    """Puerto del servidor DSU del jugador: el del perfil + el número de jugador,
    para que dos jugadores con el mismo perfil no choquen. 0 (= cualquiera libre) se respeta."""
    p = int(perfil.get("salidas", {}).get("dsu_puerto", 26761) or 0)
    return p + indice if p else 0


class Jugador:
    def __init__(self, indice, perfil):
        self.indice = indice
        self.motor = Motor(indice)
        self.perfil = perfil
        self.sucio = False
        self.motor.poner_perfil(perfil)

    @property
    def nombre(self):
        return nombre(self.indice)

    def poner_perfil(self, perfil, sucio):
        self.perfil = perfil
        self.sucio = sucio
        self.motor.poner_perfil(perfil)


def activar_en_orden(motores, timeout=3.0):
    """Activa las salidas de cada motor en orden, esperando a que el anterior haya
    creado sus controles virtuales. Si alguno ya estaba activo, primero se desactivan
    todos: así el Jugador 1 siempre queda como el primer control XInput.

    Solo espera a los motores cuyo hilo está corriendo (los demás aplican la orden
    en cuanto se conecten). Devuelve la lista de motores que confirmaron a tiempo.
    """
    def esperar(m, cambio):
        m.salidas_listas.clear()
        cambio()
        if m.corriendo:
            return m.salidas_listas.wait(timeout)
        return False

    if any(m.jugando for m in motores):
        for m in motores:
            if m.jugando:
                esperar(m, lambda m=m: m.jugar(False))
        time.sleep(0.2)          # que Windows termine de quitar los controles
    listos = []
    for m in motores:
        if esperar(m, lambda m=m: m.jugar(True)):
            listos.append(m)
    return listos


def avisos(jugadores, destinos):
    """Problemas de configuración entre jugadores. `destinos[i]` = (ip, puerto) del jugador i
    (o None si no tiene IP). Devuelve una lista de textos (L)."""
    out = []
    vistos = {}
    for j, d in zip(jugadores, destinos):
        if not d or not d[0]:
            continue
        clave = (d[0].strip(), int(d[1]), j.perfil.get("slot"))
        if clave in vistos:
            a, b = vistos[clave].indice + 1, j.indice + 1
            out.append(L(f"Jugador {a} y Jugador {b} apuntan al mismo dispositivo ({d[0]}:{d[1]}). "
                         "Cada jugador necesita su propio teléfono (o un slot distinto).",
                         f"Player {a} and Player {b} point to the same device ({d[0]}:{d[1]}). "
                         "Each player needs their own phone (or a different slot)."))
        else:
            vistos[clave] = j
    for j in jugadores:
        s = j.perfil.get("salidas", {})
        if s.get("ds4") and s.get("xbox"):
            n = j.indice + 1
            out.append(L(f"Jugador {n} tiene DualShock 4 y Xbox 360 a la vez: el juego verá dos controles de ese "
                         "jugador.", f"Player {n} has both DualShock 4 and Xbox 360 enabled: the game will see two "
                         "controllers for that player."))
    tipos = {("ds4" if j.perfil["salidas"].get("ds4") else "") + ("xbox" if j.perfil["salidas"].get("xbox") else "")
             for j in jugadores}
    if len(tipos) > 1:
        out.append(L("Los jugadores usan tipos de control virtual distintos: algunos juegos ordenan primero los de "
                     "Xbox. Para juegos cooperativos lo más seguro es Xbox 360 en todos.",
                     "The players use different virtual controller types: some games list Xbox controllers first. "
                     "For co-op games the safest choice is Xbox 360 for everyone."))
    return out


def solo_xbox(perfil):
    """Copia del perfil con solo el control Xbox 360 (lo más compatible para cooperativo local)."""
    p = copy.deepcopy(perfil)
    p["salidas"].update(ds4=False, xbox=True, dsu=False)
    return p
