"""Pruebas del nodo MUR embebido en la app Android (mobile.py) y netinfo.

- netinfo: elección de la IP de LAN (evita loopback/VPN) con interfaces simuladas.
- mobile: arranque real del nodo (uvicorn en hilo), API REST y QR de
  configuración, idempotencia y parada limpia.
- container: modo degradado sin alembic.ini (como en el APK con Chaquopy).
"""

from __future__ import annotations

import socket

import httpx
import pytest

from mur_node import mobile, netinfo


def _puerto_libre() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_estado_inicial_detenido():
    estado = mobile.estado()
    assert estado["activo"] is False


def test_lan_ip_devuelve_ip_valida():
    ip = netinfo.lan_ip()
    assert isinstance(ip, str) and ip
    assert ip != "0.0.0.0"
    assert not ip.startswith("169.254.")


def test_lan_ip_prefiere_wlan_y_evita_vpn(monkeypatch):
    ips = {
        "lo": "127.0.0.1",
        "tun0": "10.8.0.2",
        "rmnet0": "10.1.2.3",
        "wlan0": "192.168.1.50",
    }
    monkeypatch.setattr(
        netinfo, "_nombres_interfaces", lambda: ["lo", "tun0", "rmnet0", "wlan0"]
    )
    monkeypatch.setattr(netinfo, "_ip_de_interfaz", lambda nombre: ips.get(nombre))
    assert netinfo.lan_ip() == "192.168.1.50"


def test_lan_ip_sin_interfaces_usa_fallback(monkeypatch):
    monkeypatch.setattr(netinfo, "_nombres_interfaces", lambda: [])
    ip = netinfo.lan_ip()
    assert isinstance(ip, str) and ip


def test_container_sin_migraciones_usa_create_all(tmp_path, monkeypatch):
    from mur_node import container as modulo_container
    from mur_node.config import NodeConfig

    monkeypatch.setattr(modulo_container, "REPO_ROOT", tmp_path)
    config = NodeConfig(data_dir=tmp_path / "nodo", mdns_enabled=False)
    contenedor = modulo_container.NodeContainer(config)
    assert contenedor.mur_id.startswith("mur_")
    assert (tmp_path / "nodo" / "mur.db").exists()


def test_nodo_embebido_arranca_sirve_api_y_se_detiene(tmp_path):
    puerto = _puerto_libre()
    base = f"http://127.0.0.1:{puerto}"
    try:
        estado = mobile.iniciar(
            str(tmp_path / "movil"),
            host="127.0.0.1",
            port=puerto,
            name="MUR-MOVIL-TEST",
            capabilities="summarization",
        )
        assert estado["activo"] is True, estado
        assert estado["estado"] == "activo"
        assert estado["url"] == base
        assert estado["token"]
        assert estado["mur_id"].startswith("mur_")

        with httpx.Client(timeout=5.0) as cliente:
            salud = cliente.get(f"{base}/api/system/health")
            assert salud.status_code == 200
            assert salud.json()["mur_id"] == estado["mur_id"]
            assert salud.json()["name"] == "MUR-MOVIL-TEST"

            qr = cliente.get(
                f"{base}/api/system/qr-config",
                headers={"Authorization": f"Bearer {estado['token']}"},
            )
            assert qr.status_code == 200
            datos = qr.json()
            assert datos["token"] == estado["token"]
            assert datos["qr_base64"].startswith("data:image/png;base64,")
            assert "mur://config" in datos["config_url"]

        # iniciar de nuevo es idempotente mientras está activo
        repetido = mobile.iniciar(str(tmp_path / "movil"), host="127.0.0.1", port=puerto)
        assert repetido["activo"] is True
        assert repetido["mur_id"] == estado["mur_id"]
    finally:
        final = mobile.detener()

    assert final["activo"] is False
    assert final["estado"] == "detenido"
    with pytest.raises(httpx.HTTPError):
        with httpx.Client(timeout=1.0) as cliente:
            cliente.get(f"{base}/api/system/health")
