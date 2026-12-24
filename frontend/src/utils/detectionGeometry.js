export function normalizedBox(bbox) {
  if (!bbox) return null;
  const values = Array.isArray(bbox)
    ? bbox
    : [bbox.x_min ?? bbox.x1, bbox.y_min ?? bbox.y1, bbox.x_max ?? bbox.x2, bbox.y_max ?? bbox.y2];
  if (values.length !== 4 || values.some((value) => !Number.isFinite(Number(value)))) return null;
  const [x1, y1, x2, y2] = values.map(Number);
  const left = Math.min(1, Math.max(0, x1));
  const top = Math.min(1, Math.max(0, y1));
  const right = Math.min(1, Math.max(left, x2));
  const bottom = Math.min(1, Math.max(top, y2));
  return { left, top, width: right - left, height: bottom - top };
}

export function labelPosition(box) {
  if (!box) return null;
  return {
    left: `${Math.min(98, Math.max(2, box.left * 100))}%`,
    top: `${Math.min(96, Math.max(4, box.top * 100))}%`,
  };
}
