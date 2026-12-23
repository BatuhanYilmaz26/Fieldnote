// The author's voice: saved on the server and used by every writing prompt.
export function createVoiceController({ api, showError, announce }) {
  const $ = (id) => document.getElementById(id);
  const lines = (id) => $(id).value.split(/[\n,]/).map((value) => value.trim()).filter(Boolean);
  let dirty = false;
  let saved = false;

  function show(profile) {
    $("voice-about").value = profile.about;
    $("voice-opinions").value = profile.opinions;
    $("voice-samples").value = profile.samples.join("\n---\n");
    $("voice-avoid").value = profile.avoid.join("\n");
    $("voice-interests").value = profile.interests.join("\n");
  }

  function hint() { $("voice-hint").hidden = saved; }

  async function load() {
    if (dirty) return;
    const result = await api("/api/v1/profile");
    saved = result.saved; show(result.profile); hint();
  }

  $("voice-form").addEventListener("input", () => { dirty = true; $("voice-status").textContent = "Unsaved changes."; });
  $("voice-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    $("voice-save").disabled = true;
    try {
      const result = await api("/api/v1/profile", { method: "PUT", body: {
        about: $("voice-about").value.trim(), opinions: $("voice-opinions").value.trim(),
        samples: $("voice-samples").value.split(/\n\s*---\s*\n/).map((value) => value.trim()).filter(Boolean),
        avoid: lines("voice-avoid"), interests: lines("voice-interests"),
      } });
      dirty = false; saved = true; show(result.profile); hint();
      $("voice-status").textContent = "Saved. New drafts use this voice.";
      announce("Your voice is saved.");
    } catch (error) {
      $("voice-status").textContent = "Not saved. Use up to five samples of 2,000 characters each, and short phrases in the lists.";
      showError(error);
    } finally { $("voice-save").disabled = false; }
  });
  return { load, isDirty: () => dirty };
}
