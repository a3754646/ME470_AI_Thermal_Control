import requests

url = "http://127.0.0.1:8000/control/step"

temps = [20.0, 21.0]
ambient = 19.0
dt = 60.0

for step in range(20):

    response = requests.post(
        url,
        json={
            "temperatures_c": temps,
            "dt_seconds": dt
        },
        timeout=5
    )
    response.raise_for_status()

    commands = response.json()["commands"]

    old = temps.copy()

    # Simplified two-chamber thermal model
    for i in range(2):
        j = 1 - i
        rate = (
            0.007 * commands[i]
            + 0.0003 * (ambient - old[i])
            + 0.0002 * (old[j] - old[i])
        )
        temps[i] += dt * rate

    print(
        f"Step {step+1}: "
        f"T = {[round(t, 2) for t in temps]}, "
        f"u = {commands}"
    )
