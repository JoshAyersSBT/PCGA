// Shared settings contract: draft, explicit commit/cancel, optimistic revision.
// Refreshes can update the server snapshot without overwriting unsaved edits.
(function (root) {
  class SettingsDraft {
    constructor(value, revision) { this.accept(value, revision); }
    accept(value, revision) {
      this.saved = structuredClone(value); this.value = structuredClone(value);
      this.revision = revision;
    }
    set(key, value) { this.value[key] = value; }
    get dirty() { return Object.keys(this.saved).some(key => JSON.stringify(this.saved[key]) !== JSON.stringify(this.value[key])); }
    refresh(value, revision) { if (!this.dirty) this.accept(value, revision); }
    cancel(value = this.saved, revision = this.revision) { this.accept(value, revision); }
  }
  root.PcgaSettingsDraft = SettingsDraft;
})(globalThis);
