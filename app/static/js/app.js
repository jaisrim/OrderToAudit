document.addEventListener("DOMContentLoaded", () => {
  // Mobile sidebar drawer toggle
  const toggleBtn = document.getElementById("sidebarToggle");
  const sidebar = document.getElementById("erpSidebar");
  if (toggleBtn && sidebar) {
    toggleBtn.addEventListener("click", () => {
      const open = sidebar.classList.toggle("is-open");
      toggleBtn.setAttribute("aria-expanded", open ? "true" : "false");
    });
    document.addEventListener("click", (e) => {
      if (
        sidebar.classList.contains("is-open") &&
        !sidebar.contains(e.target) &&
        !toggleBtn.contains(e.target)
      ) {
        sidebar.classList.remove("is-open");
        toggleBtn.setAttribute("aria-expanded", "false");
      }
    });
  }

  // Accessible validation synchronization (:user-invalid + fallback)
  const linkError = (el, shown) => {
    const errorId = el.dataset.error;
    if (!errorId) return;
    const ids = (el.getAttribute("aria-describedby") || "")
      .split(/\s+/)
      .filter((id) => id && id !== errorId);
    if (shown) ids.push(errorId);
    if (ids.length) el.setAttribute("aria-describedby", ids.join(" "));
    else el.removeAttribute("aria-describedby");
  };

  const supportsUserInvalid = CSS.supports("selector(:user-invalid)");
  const dirtyState = new WeakMap();

  const updateValidation = (el) => {
    if (!el.matches?.("input, select, textarea") || !el.willValidate) return;
    let isInvalid = false;
    if (supportsUserInvalid) {
      isInvalid = el.matches(":user-invalid");
    } else {
      const st = dirtyState.get(el);
      if (st?.hasBlurred) {
        isInvalid = !el.validity.valid;
        el.classList.toggle("user-invalid-fallback", isInvalid);
        el.classList.toggle("user-valid-fallback", !isInvalid);
      }
    }
    el.setAttribute("aria-invalid", isInvalid ? "true" : "false");
    linkError(el, isInvalid);
  };

  document.querySelectorAll("input, select, textarea").forEach((el) => {
    if (el.willValidate) el.setAttribute("aria-invalid", "false");
  });

  document.addEventListener(
    "blur",
    (e) => {
      const el = e.target;
      if (!el.matches?.("input, select, textarea")) return;
      const st = dirtyState.get(el) || { hasInteracted: false, hasBlurred: false };
      st.hasBlurred = true;
      dirtyState.set(el, st);
      updateValidation(el);
    },
    true
  );

  document.addEventListener("input", (e) => {
    const el = e.target;
    if (!el.matches?.("input, select, textarea")) return;
    const st = dirtyState.get(el) || { hasInteracted: false, hasBlurred: false };
    st.hasInteracted = true;
    dirtyState.set(el, st);
    updateValidation(el);
  });

  document.addEventListener(
    "invalid",
    (e) => {
      const el = e.target;
      dirtyState.set(el, { hasInteracted: true, hasBlurred: true });
      updateValidation(el);
    },
    true
  );
});
