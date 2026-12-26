export const IMAGE_EXTENSIONS = [".png", ".jpg", ".jpeg", ".webp"];
export const MAX_IMAGE_BYTES = 25 * 1024 * 1024;

export const IMAGE_MIME_TYPES = new Set([
  "image/png",
  "image/jpeg",
  "image/jpg",
  "image/webp",
]);

export const IMAGE_ACCEPT = [
  "image/png",
  "image/jpeg",
  "image/webp",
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

  if ((hasValidExt && (!mime || hasValidMime)) || (!ext && hasValidMime)) {
    if (typeof file.size === "number" && file.size > MAX_IMAGE_BYTES) {
      return {
        valid: false,
        reason: "File is too large. Maximum size is 25 MB per image.",
      };
    }
    return { valid: true };
  }

  return {
    valid: false,
    reason: "Unsupported file type. Use PNG, JPG, or WebP images.",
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
