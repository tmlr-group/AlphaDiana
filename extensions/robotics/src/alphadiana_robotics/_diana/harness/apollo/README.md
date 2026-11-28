# Apollo robotics harness additions

The companion extends the base [Apollo harness](../../../../../../../alphadiana/harness/apollo/README.md)
with [robotics episode execution](robotics/README.md). The text harness remains
in the base wheel; robotics runtime files ship in the companion wheel.

Start in `robotics/agent.py` for execution, `robotics/worker.py` for child
requests and `robotics/slots.py` for GPU and port leases. Scoring belongs to
[scorer/robotics.py](../../scorer/robotics.py), and saved summaries belong to
[results/inspection/robotics.py](../../results/inspection/robotics.py).

Parent guide: [Robotics harnesses](../README.md).
