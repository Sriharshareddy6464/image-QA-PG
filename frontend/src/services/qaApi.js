const API_BASE = import.meta.env.VITE_API_BASE ?? "";

const FIELDS = {
  characterReference: "character_reference",
  environmentReference: "environment_reference",
  mastershotReference: "mastershot_reference",
  generatedImage: "generated_image",
};

export async function analyzeProduction({
  characterReference,
  environmentReference,
  mastershotReference,
  generatedImage,
  originalPrompt,
}) {
  const form = new FormData();
  form.append(FIELDS.characterReference, characterReference);
  form.append(FIELDS.environmentReference, environmentReference);
  form.append(FIELDS.mastershotReference, mastershotReference);
  form.append(FIELDS.generatedImage, generatedImage);
  form.append("original_prompt", originalPrompt.trim());

  let response;
  try {
    response = await fetch(`${API_BASE}/api/qa/analyze`, {
      method: "POST",
      body: form,
    });
  } catch {
    throw new Error(
      "Cannot reach the QA API. Make sure the backend is running on port 8000.",
    );
  }

  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(data?.detail || `Request failed with status ${response.status}.`);
  }
  return data;
}

export async function checkHealth() {
  try {
    const response = await fetch(`${API_BASE}/api/health`);
    if (!response.ok) return { online: false, aiConfigured: false };
    const data = await response.json();
    return { online: true, aiConfigured: Boolean(data.ai_configured) };
  } catch {
    return { online: false, aiConfigured: false };
  }
}
