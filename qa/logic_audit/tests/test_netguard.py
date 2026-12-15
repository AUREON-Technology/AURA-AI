import socket, pytest
from aura_logic import netguard

def test_blocks_external_and_records():
    netguard.install(enforce=True)
    s = socket.socket()
    with pytest.raises(netguard.EgressViolation):
        s.connect(("93.184.216.34", 80))
    with pytest.raises(netguard.EgressViolation):
        socket.getaddrinfo("api.openai.com", 443)
    r = netguard.report()
    assert r["violation_count"] >= 2
    assert any(v["host"] == "api.openai.com" for v in r["violations"])

def test_loopback_allowed():
    netguard.install(enforce=True)
    before = netguard.report()["violation_count"]
    srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1)
    c = socket.socket(); c.connect(srv.getsockname()); c.close(); srv.close()
    assert netguard.report()["violation_count"] == before
