from fastapi import APIRouter, Depends, HTTPException
from backend.app.schemas.schemas import HardwareCommandRequest, HardwareStatusResponse

router = APIRouter(prefix="/api/hardware", tags=["Hardware & Actuation"])

def get_door_service():
    from backend.app.main import app_state
    return app_state.door_service

@router.get("/status", response_model=HardwareStatusResponse)
def get_hardware_status(sync: bool = False, door_service = Depends(get_door_service)):
    """Returns real-time Arduino/ESP32 connection status, door state, and lockout metrics."""
    return door_service.get_hardware_status(sync_with_hardware=sync)

@router.post("/command")
def execute_hardware_command(
    body: HardwareCommandRequest,
    door_service = Depends(get_door_service)
):
    """Executes a manual command on the Arduino/ESP32 door controller (UNLOCK, LOCK, OPEN, CLOSE, PING, STATUS)."""
    cmd = body.command
    if cmd in ("OPEN", "UNLOCK"):
        ok, msg = door_service.manual_open(cmd=cmd)
    elif cmd in ("CLOSE", "LOCK"):
        ok, msg = door_service.manual_close(cmd=cmd)
    elif cmd == "PING":
        ok = door_service.ping_hardware()
        msg = "PONG received from ESP32/Arduino." if ok else "PING timeout / no response."
    elif cmd == "STATUS":
        ok, st = door_service.arduino.get_status()
        msg = f"ESP32 status: {st}" if ok else f"STATUS query failed: {st}"
    elif cmd == "TEST":
        # Cycle servo/relay: UNLOCK -> 3s -> LOCK
        def cycle():
            door_service.manual_open(cmd="UNLOCK")
            import time; time.sleep(3.0)
            door_service.manual_close(cmd="LOCK")
        import threading
        threading.Thread(target=cycle, daemon=True).start()
        ok, msg = True, "Hardware test cycle initiated (Unlock -> 3s -> Lock)."
    else:
        raise HTTPException(status_code=400, detail="Invalid command.")

    if not ok:
        raise HTTPException(status_code=500, detail=msg)
    return {"success": ok, "message": msg, "door_state": door_service.current_state}

@router.post("/connect")
def connect_serial(port: str = "AUTO", door_service = Depends(get_door_service)):
    """Initiates serial connection to Arduino/ESP32 on specified or auto-discovered COM port."""
    ok = door_service.arduino.serial.connect(port)
    return {
        "success": ok,
        "port": door_service.arduino.serial.port,
        "is_mock": door_service.arduino.serial.is_mock,
        "message": f"Connected to {door_service.arduino.serial.port}." if ok else f"Failed to connect to {port}."
    }

@router.post("/disconnect")
def disconnect_serial(door_service = Depends(get_door_service)):
    """Disconnects from the active serial COM port."""
    door_service.arduino.serial.disconnect()
    return {"success": True, "message": "Serial connection closed."}
