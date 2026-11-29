"""La interfaz con dos jugadores: dos dispositivos simulados, cada uno con su IP,
su calibración y su perfil; activar los dos; guardar y reabrir.

No crea controles virtuales (eso lo cubre test_jugadores.py con XInput).
"""
import json
import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QMessageBox  # noqa: E402

from app.core import perfiles as PF  # noqa: E402
from app.core.motor import CONECTADO, DETENIDO  # noqa: E402
from app.tests.simulador import SimuladorApp  # noqa: E402
from app.tests.test_ui import _bombear, _foto, _robot_ui, qt  # noqa: E402,F401

SOLO_DSU = {"ds4": False, "xbox": False, "dsu": True, "dsu_puerto": 0}


def test_dos_jugadores_en_la_interfaz(qt, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DSU_PAD_DATOS", str(tmp_path))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: QMessageBox.Ok)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: QMessageBox.Ok)
    from app.ui.ventana import Ventana

    with SimuladorApp(semilla=1) as s1, SimuladorApp(semilla=2) as s2:
        v = Ventana()
        v.show()
        j1, j2 = v.jugadores
        for j in v.jugadores:
            j.perfil["salidas"] = dict(SOLO_DSU)
        con = v.paginas["Conexión"]

        # --- Jugador 1
        assert v.jugador is j1 and v.b_jug[0].isChecked()
        con.ip.setCurrentText("127.0.0.1")
        con.puerto.setValue(s1.puerto)
        con.conectar()
        assert _bombear(qt, 5, lambda: j1.motor.estado == CONECTADO)

        # --- Jugador 2: su página de conexión empieza vacía
        v.poner_jugador(1)
        assert v.jugador is j2 and v.motor is j2.motor and v.b_jug[1].isChecked() and not v.b_jug[0].isChecked()
        assert con.ip.currentText() == "" and con.puerto.value() == 26760
        assert "2" in con.t_disp.findChild(type(con.estado), "titulo_tarjeta").text()
        con.ip.setCurrentText("127.0.0.1")
        con.puerto.setValue(s2.puerto)
        con.conectar()
        assert _bombear(qt, 5, lambda: j2.motor.estado == CONECTADO)
        assert j1.motor.estado == CONECTADO                       # el Jugador 1 sigue
        assert j1.motor._destino[1] == s1.puerto and j2.motor._destino[1] == s2.puerto
        guardado = json.load(open(os.path.join(str(tmp_path), "ajustes.json"), encoding="utf-8"))
        assert guardado["puerto"] == s1.puerto and guardado["jugador2"]["puerto"] == s2.puerto
        _bombear(qt, 0.3)
        _foto(v, "j2_1_conexion")

        # --- calibrar SOLO al Jugador 2 (el asistente escucha su motor)
        v.ir("Calibración")
        cal = v.paginas["Calibración"]
        cal.iniciar()
        _robot_ui(qt, s2, cal, prefijo="j2_2_asistente_")
        assert j2.perfil["calibrado"] and j2.sucio
        assert not j1.perfil["calibrado"] and not j1.sucio
        j2.perfil["nombre"] = "Jugador dos"
        v.guardar_perfil()
        assert "Jugador dos" in PF.listar() and not j2.sucio

        # cambiar de jugador a mitad del asistente lo cancela (no se mezclan los datos)
        cal.iniciar()
        assert cal.modo == "pasos"
        v.poner_jugador(0)
        assert cal.modo == "inicio" and v.jugador is j1
        assert v.paginas["Conexión"].ip.currentText() == "127.0.0.1"
        assert v.paginas["Conexión"].puerto.value() == s1.puerto

        # --- Jugar: activar los dos
        v.ir("Jugar")
        jug = v.paginas["Jugar"]
        v.jugar_todos()
        assert _bombear(qt, 5, lambda: all(j.motor.foto().salidas == ["Servidor DSU"] for j in v.jugadores))
        _bombear(qt, 0.3)
        textos = [t.text() for _, t in jug.jug]
        assert "Jugador dos" in textos[1] and "127.0.0.1" in textos[0]
        assert jug.b_todos.text().startswith("■")
        assert jug.t_avisos.text() == ""                          # IP iguales pero puertos distintos
        s2.presionar("F_IZQ")
        assert _bombear(qt, 2, lambda: j2.motor.foto().logico.presionados() == ["A"])
        assert j1.motor.foto().logico.presionados() == []
        s2.soltar()
        _foto(v, "j2_3_jugar_activos")

        # desactivar todos
        v.jugar_todos()
        assert _bombear(qt, 3, lambda: not any(j.motor.foto().salidas for j in v.jugadores))

        # --- mismo dispositivo para los dos: aviso
        v.ajustes["jugador2"]["puerto"] = s1.puerto
        _bombear(qt, 0.2)
        assert "mismo dispositivo" in jug.t_avisos.text()
        v.ajustes["jugador2"]["puerto"] = s2.puerto

        # --- Xbox 360 para los dos (sin activar: no se crea nada)
        v.usar_xbox_todos()
        for j in v.jugadores:
            assert j.perfil["salidas"]["xbox"] and not j.perfil["salidas"]["ds4"] and j.sucio
        _bombear(qt, 0.2)
        _foto(v, "j2_4_jugar_xbox")

        # --- cerrar guarda los dos perfiles (la pregunta responde «Sí»)
        j1.perfil["nombre"] = "Jugador uno"
        v.close()
        for j in v.jugadores:
            assert j.motor.estado == DETENIDO
        assert PF.cargar("Jugador uno")["salidas"]["xbox"]
        assert PF.cargar("Jugador dos")["salidas"]["xbox"] and PF.cargar("Jugador dos")["calibrado"]

        # --- reabrir: cada jugador recupera su perfil y su dispositivo
        v2 = Ventana()
        try:
            assert v2.jugadores[1].perfil["nombre"] == "Jugador dos"
            assert v2.jugadores[0].perfil["nombre"] == "Jugador uno"
            v2.poner_jugador(1)
            assert v2.paginas["Conexión"].puerto.value() == s2.puerto
            assert "Jugador 2" in v2.windowTitle() or "Player 2" in v2.windowTitle()
        finally:
            v2.close()
