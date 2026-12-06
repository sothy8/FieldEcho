import React, { useRef, useState } from "react";

function VirtualJoystick({ label, onChange }) {
  const padRef = useRef(null);
  const pointerIdRef = useRef(null);
  const [knobPos, setKnobPos] = useState({ xPct: 50, yPct: 50 });
  const [readout, setReadout] = useState("0.0, 0.0");

  const updateStick = (clientX, clientY) => {
    const rect = padRef.current.getBoundingClientRect();
    const radius = rect.width / 2 - 20;
    const cx = rect.left + rect.width / 2;
    const cy = rect.top + rect.height / 2;

    let dx = clientX - cx;
    let dy = clientY - cy;
    const dist = Math.hypot(dx, dy);
    if (dist > radius) {
      dx = (dx / dist) * radius;
      dy = (dy / dist) * radius;
    }

    setKnobPos({
      xPct: 50 + (dx / rect.width) * 100,
      yPct: 50 + (dy / rect.height) * 100,
    });

    const nx = +(dx / radius).toFixed(2);
    const ny = +(-dy / radius).toFixed(2);
    setReadout(`${ny.toFixed(1)}, ${nx.toFixed(1)}`);
    onChange(nx, ny);
  };

  const resetStick = () => {
    pointerIdRef.current = null;
    setKnobPos({ xPct: 50, yPct: 50 });
    setReadout("0.0, 0.0");
    onChange(0, 0);
  };

  return (
    <div className="joystick-group">
      <div
        ref={padRef}
        className="joystick-pad"
        onPointerDown={(e) => {
          e.preventDefault();
          pointerIdRef.current = e.pointerId;
          padRef.current.setPointerCapture(e.pointerId);
          updateStick(e.clientX, e.clientY);
        }}
        onPointerMove={(e) => {
          if (pointerIdRef.current !== e.pointerId) return;
          updateStick(e.clientX, e.clientY);
        }}
        onPointerUp={resetStick}
        onPointerCancel={resetStick}
      >
        <div className="joystick-crosshair" />
        <div
          className="joystick-knob"
          style={{ left: `${knobPos.xPct}%`, top: `${knobPos.yPct}%` }}
        />
      </div>
      <div className="joystick-caption">
        {label} <span>{readout}</span>
      </div>
    </div>
  );
}

export default function FlightController({ onCommand, onStickChange }) {
  const sticksRef = useRef({ roll: 0, pitch: 0, throttle: 0, yaw: 0 });
  const lastSentRef = useRef(0);

  const pushControls = (force = false) => {
    const now = Date.now();
    if (!force && now - lastSentRef.current < 70) return;
    lastSentRef.current = now;
    onStickChange({ ...sticksRef.current });
  };

  return (
    <div className="controller-card">
      <div className="controller-header">
        <span className="controller-title">E88 Pro Flight Controller</span>
        <div className="cmd-buttons">
          <button onClick={() => onCommand("takeoff")} className="btn btn-success btn-xs">
            Takeoff
          </button>
          <button onClick={() => onCommand("land")} className="btn btn-secondary btn-xs">
            Land
          </button>
          <button onClick={() => onCommand("calibrate")} className="btn btn-ghost btn-xs">
            Calibrate
          </button>
          <button onClick={() => onCommand("emergency_stop")} className="btn btn-danger btn-xs">
            STOP
          </button>
        </div>
      </div>

      <div className="joysticks-row">
        <VirtualJoystick
          label="Throttle / Yaw"
          onChange={(yaw, throttle) => {
            sticksRef.current.yaw = yaw;
            sticksRef.current.throttle = throttle;
            pushControls(yaw === 0 && throttle === 0);
          }}
        />
        <VirtualJoystick
          label="Pitch / Roll"
          onChange={(roll, pitch) => {
            sticksRef.current.roll = roll;
            sticksRef.current.pitch = pitch;
            pushControls(roll === 0 && pitch === 0);
          }}
        />
      </div>
    </div>
  );
}
