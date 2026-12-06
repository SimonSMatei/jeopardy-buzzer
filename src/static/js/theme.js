// Switch a page to the theme the server chose ("classic" or "christmas").
// Add ?theme=christmas or ?theme=classic to any page's address to preview a theme.

// options.snow: false for control pages, where falling snow would just get in the way.
export function applyTheme(serverTheme, { snow = true } = {}) {
  const forced = new URLSearchParams(location.search).get("theme");
  const theme = forced || serverTheme || "classic";
  document.body.classList.remove("theme-classic", "theme-christmas");
  document.body.classList.add(`theme-${theme}`);
  if (theme === "christmas" && snow) makeSnow();
}

function makeSnow() {
  if (document.querySelector(".snow")) return; // already falling
  const snow = document.createElement("div");
  snow.className = "snow";
  snow.setAttribute("aria-hidden", "true");
  for (let i = 0; i < 40; i++) {
    const flake = document.createElement("span");
    flake.textContent = "❄";
    flake.style.left = `${Math.random() * 100}vw`;
    flake.style.fontSize = `${0.8 + Math.random() * 1.6}vw`;
    flake.style.animationDuration = `${12 + Math.random() * 16}s`;
    flake.style.animationDelay = `${-Math.random() * 28}s`; // start mid-fall
    snow.append(flake);
  }
  document.body.prepend(snow);
}
