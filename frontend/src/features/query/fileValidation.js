export const IMAGE_EXTENSIONS = [
  ".png",
  ".jpg",
  ".jpeg",
  ".webp",
  ".gif",
  ".bmp",
  ".tif",
  ".tiff",
  ".avif",
];

export const IMAGE_MIME_TYPES = new Set([
  "image/png",
  "image/jpeg",
  "image/jpg",
  "image/webp",
  "image/gif",
  "image/bmp",
  "image/tiff",
  "image/avif",
]);

export const IMAGE_ACCEPT = [
  "image/png",
  "image/jpeg",
  "image/webp",
  "image/gif",
  "image/bmp",
  "image/tiff",
  "image/avif",
  ...IMAGE_EXTENSIONS,
].join(",");

export const SHEET_EXTENSIONS = [
  ".xlsx",
  ".csv",
  ".pdf",
  ".docx",
  ".md",
  ".txt",
];

export const SHEET_ACCEPT = SHEET_EXTENSIONS.join(",");

function getExtension(name = "") {
  const index = name.lastIndexOf(".");
  if (index === -1) return "";
  return name.slice(index).toLowerCase();
}

export function validateImageFile(file) {
  if (!file) {
    return { valid: false, reason: "Missing file." };
  }
  const ext = getExtension(file.name);
  const mime = (file.type || "").toLowerCase();
  const hasValidExt = IMAGE_EXTENSIONS.includes(ext);
  const hasValidMime = IMAGE_MIME_TYPES.has(mime);

  if (hasValidExt && (!mime || hasValidMime || mime.startsWith("image/"))) {
    return { valid: true };
  }
  if (!ext && hasValidMime) {
    return { valid: true };
  }

  return {
    valid: false,
    reason: "Unsupported file type. Use PNG, JPG, WebP, GIF, BMP, TIFF, or AVIF images.",
  };
}

export function validateSheetFile(file) {
  if (!file) {
    return { valid: false, reason: "Missing file." };
  }
  const ext = getExtension(file.name);
  if (SHEET_EXTENSIONS.includes(ext)) {
    return { valid: true };
  }
  return {
    valid: false,
    reason: "Unsupported file type. Use xlsx, csv, pdf, docx, md, or txt.",
  };
}

export function formatRejectedMessage(rejected, fallbackLabel = "file") {
  if (!rejected || rejected.length === 0) return "";
  if (rejected.length === 1) {
    const item = rejected[0];
    return `Rejected "${item.name || fallbackLabel}": ${item.reason}`;
  }
  const names = rejected.map((item) => `"${item.name || fallbackLabel}"`).join(", ");
  return `Rejected ${names}. ${rejected[0].reason}`;
}

export function formatFileSize(bytes) {
  if (typeof bytes !== "number" || Number.isNaN(bytes) || bytes < 0) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
