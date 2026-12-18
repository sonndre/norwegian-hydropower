"use strict";

// Both panels are local. Moving focus can select a panel immediately.
function bindTabs(tabs, panelFor) {
  function select(current) {
    for (const tab of tabs) {
      const selected = tab === current;
      tab.setAttribute("aria-selected", String(selected));
      tab.tabIndex = selected ? 0 : -1;
      panelFor(tab).hidden = !selected;
    }
    current.focus();
  }

  tabs.forEach((tab, index) => {
    tab.onclick = () => select(tab);
    tab.onkeydown = event => {
      if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
      const n = tabs.length;
      let next;
      switch (event.key) {
        case "Home": next = 0; break;
        case "End": next = n - 1; break;
        case "ArrowLeft": next = (index + n - 1) % n; break;
        case "ArrowRight": next = (index + 1) % n; break;
        default: return; // Native buttons handle Space and Enter.
      }
      event.preventDefault();
      select(tabs[next]);
    };
  });
}

if (typeof module !== "undefined") module.exports = {bindTabs};
