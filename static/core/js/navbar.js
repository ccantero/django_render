(function () {
  document.documentElement.classList.remove("no-js");
  var toggler = document.querySelector(".navbar-toggler");
  if (!toggler) {
    return;
  }
  var menu = document.getElementById(toggler.getAttribute("aria-controls"));
  if (!menu) {
    return;
  }
  toggler.addEventListener("click", function () {
    var open = menu.classList.toggle("show");
    toggler.setAttribute("aria-expanded", open ? "true" : "false");
  });
})();
