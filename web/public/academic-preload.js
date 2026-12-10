// Academic tutor: start the 3D character download in parallel with the app bundle (same attributes as
// preloadAvatar() in src/components/app-shell, which skips when this link already exists).
if (location.pathname.indexOf("/academic") === 0) {
  var assets = [["fetch", "/custom_avatar.glb", "avatar"], ["image", "/manglara-poster.webp", "poster"], ["image", "/mangrove-still.webp", "backdrop"]];
  for (var i = 0; i < assets.length; i++) {
    var link = document.createElement("link");
    link.rel = "preload";
    link.as = assets[i][0];
    link.href = assets[i][1];
    if (assets[i][0] === "fetch") link.crossOrigin = "anonymous";
    link.setAttribute("data-preload", assets[i][2]);
    document.head.appendChild(link);
  }
}
