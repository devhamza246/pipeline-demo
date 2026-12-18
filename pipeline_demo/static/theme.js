// Runs before first paint (blocking, external) so the saved theme never flashes.
(function () {
  try {
    var t = localStorage.getItem("pd-theme");
    if (t === "light" || t === "dark") document.documentElement.setAttribute("data-theme", t);
  } catch (e) {}
})();
