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

export function labelPlacement(box, viewport, label) {
  if (!box || !viewport?.width || !viewport?.height || !label?.width || !label?.height) return null;
  const x1 = box.left * viewport.width;
  const y1 = box.top * viewport.height;
  const x2 = (box.left + box.width) * viewport.width;
  const anchor = x1 + (x2 - x1) / 2 > viewport.width / 2 ? "right" : "left";
  const desiredX = anchor === "right" ? x2 - label.width : x1;
  const insideBox = y1 < label.height + 4;
  const desiredY = insideBox ? y1 + 2 : y1 - label.height - 2;
  return {
    x: Math.min(Math.max(0, desiredX), Math.max(0, viewport.width - label.width)),
    y: Math.min(Math.max(0, desiredY), Math.max(0, viewport.height - label.height)),
    anchor,
    insideBox,
  };
}

export function visibleDetections(accepted, filtered, showFiltered, selectedId) {
  const includeFiltered = showFiltered
    ? filtered
    : filtered.filter((item) => item.detection_id === selectedId);
  return [...accepted, ...includeFiltered];
}

export function paintOrder(detections) {
  return [...detections].sort((a, b) => {
    const boxA = normalizedBox(a.bbox_normalized ?? a.bbox);
    const boxB = normalizedBox(b.bbox_normalized ?? b.bbox);
    return (boxB?.width ?? 0) * (boxB?.height ?? 0) - (boxA?.width ?? 0) * (boxA?.height ?? 0);
  });
}

export function overlayStyleFor(selected, rejected) {
  return {
    strokeWidth: selected ? 3 : 2,
    dashArray: rejected ? "6 4" : undefined,
  };
}
