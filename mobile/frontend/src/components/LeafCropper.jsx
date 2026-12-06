import React, { useRef, useEffect } from "react";

export default function LeafCropper({ crop, onChange }) {
  const wrapRef = useRef(null);
  const dragRef = useRef({ mode: null, startX: 0, startY: 0, startCrop: null });

  const getPoint = (e) => {
    const t = e.touches ? e.touches[0] : e;
    return { x: t.clientX, y: t.clientY };
  };

  const startDrag = (mode) => (e) => {
    e.preventDefault();
    e.stopPropagation();
    const pt = getPoint(e);
    dragRef.current = {
      mode,
      startX: pt.x,
      startY: pt.y,
      startCrop: { ...crop },
    };
  };

  useEffect(() => {
    const onMove = (e) => {
      const { mode, startX, startY, startCrop } = dragRef.current;
      if (!mode || !wrapRef.current) return;
      e.preventDefault();
      const rect = wrapRef.current.getBoundingClientRect();
      const pt = getPoint(e);
      const dx = (pt.x - startX) / rect.width;
      const dy = (pt.y - startY) / rect.height;

      if (mode === "move") {
        onChange({
          ...startCrop,
          x: Math.max(0, Math.min(1 - startCrop.width, startCrop.x + dx)),
          y: Math.max(0, Math.min(1 - startCrop.height, startCrop.y + dy)),
        });
      } else if (mode === "resize") {
        onChange({
          ...startCrop,
          width: Math.max(0.1, Math.min(1 - startCrop.x, startCrop.width + dx)),
          height: Math.max(0.1, Math.min(1 - startCrop.y, startCrop.height + dy)),
        });
      }
    };

    const onEnd = () => {
      dragRef.current.mode = null;
    };

    window.addEventListener("mousemove", onMove);
    window.addEventListener("touchmove", onMove, { passive: false });
    window.addEventListener("mouseup", onEnd);
    window.addEventListener("touchend", onEnd);
    return () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("touchmove", onMove);
      window.removeEventListener("mouseup", onEnd);
      window.removeEventListener("touchend", onEnd);
    };
  }, [onChange]);

  return (
    <div ref={wrapRef} className="viewport-wrap">
      <img src="/api/drone/stream" alt="Drone Camera Feed" draggable={false} />
      <div
        className="crop-box"
        style={{
          left: `${crop.x * 100}%`,
          top: `${crop.y * 100}%`,
          width: `${crop.width * 100}%`,
          height: `${crop.height * 100}%`,
        }}
        onMouseDown={startDrag("move")}
        onTouchStart={startDrag("move")}
        title="Drag to move, drag corner to resize"
      >
        <span className="crop-label">LEAF CROP</span>
        <div
          className="crop-handle"
          onMouseDown={startDrag("resize")}
          onTouchStart={startDrag("resize")}
        />
      </div>
    </div>
  );
}
