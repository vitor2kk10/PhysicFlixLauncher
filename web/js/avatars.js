// Avatares simbólicos gerados em SVG (sem imagens externas).
const PALETTES = [
  ["#8b6cff", "#33e0c4"], ["#ff6b8b", "#ffb547"], ["#33e0c4", "#2b7fff"], ["#ffb547", "#ff5f3c"],
  ["#5b5bff", "#c56cff"], ["#1fd1a5", "#a8f05a"], ["#ff8ac5", "#8b6cff"], ["#2b7fff", "#00d4ff"],
  ["#ff5f6d", "#8b2cff"], ["#f7d046", "#33e0c4"], ["#7a8cff", "#ff9a8b"], ["#00c9a7", "#4b3cff"],
];

const MOTIFS = [
  // disco
  `<circle cx="64" cy="64" r="34" fill="#fff" opacity=".92"/><circle cx="64" cy="64" r="9" fill="url(#g)"/><path d="M64 30a34 34 0 0 1 34 34" stroke="url(#g)" stroke-width="5" fill="none" opacity=".55"/>`,
  // play
  `<path d="M50 38v52l42-26z" fill="#fff" opacity=".95" stroke="#fff" stroke-width="8" stroke-linejoin="round"/>`,
  // estrela
  `<path d="M64 28l10 22 24 3-18 16 5 24-21-12-21 12 5-24-18-16 24-3z" fill="#fff" opacity=".95"/>`,
  // lua
  `<path d="M78 30a36 36 0 1 0 22 46 28 28 0 1 1-22-46z" fill="#fff" opacity=".95"/>`,
  // claquete
  `<rect x="32" y="56" width="64" height="40" rx="8" fill="#fff" opacity=".95"/><path d="M32 46l60-14 3 12-60 14z" fill="#fff" opacity=".8"/>`,
  // planeta
  `<circle cx="64" cy="64" r="24" fill="#fff" opacity=".95"/><ellipse cx="64" cy="64" rx="44" ry="12" fill="none" stroke="#fff" stroke-width="6" opacity=".7" transform="rotate(-20 64 64)"/>`,
  // fantasminha
  `<path d="M40 96V60a24 24 0 0 1 48 0v36l-8-7-8 7-8-7-8 7-8-7z" fill="#fff" opacity=".95"/><circle cx="56" cy="60" r="5" fill="url(#g)"/><circle cx="72" cy="60" r="5" fill="url(#g)"/>`,
  // pipoca
  `<path d="M42 58h44l-6 40H48z" fill="#fff" opacity=".95"/><circle cx="50" cy="52" r="10" fill="#fff"/><circle cx="64" cy="46" r="12" fill="#fff"/><circle cx="78" cy="52" r="10" fill="#fff"/>`,
  // ondas
  `<path d="M28 58q9-12 18 0t18 0 18 0 18 0M28 76q9-12 18 0t18 0 18 0 18 0" stroke="#fff" stroke-width="8" fill="none" stroke-linecap="round" opacity=".95"/>`,
  // raio
  `<path d="M70 26L40 70h22l-6 32 32-46H66z" fill="#fff" opacity=".95"/>`,
  // coração
  `<path d="M64 98S32 78 32 56a16 16 0 0 1 32-4 16 16 0 0 1 32 4c0 22-32 42-32 42z" fill="#fff" opacity=".95"/>`,
  // olhos
  `<circle cx="48" cy="64" r="16" fill="#fff"/><circle cx="80" cy="64" r="16" fill="#fff"/><circle cx="52" cy="66" r="7" fill="#0b0c12"/><circle cx="84" cy="66" r="7" fill="#0b0c12"/>`,
];

export function avatarSvg(i) {
  const [a, b] = PALETTES[i % PALETTES.length];
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient></defs><rect width="128" height="128" fill="url(#g)"/><circle cx="104" cy="18" r="40" fill="#fff" opacity=".12"/>${MOTIFS[i % MOTIFS.length]}</svg>`;
  return "data:image/svg+xml;base64," + btoa(svg);
}

export const AVATARS = Array.from({ length: 12 }, (_, i) => avatarSvg(i));

// Reduz uma foto escolhida para 256×256 (data URL JPEG)
export function photoToAvatar(file) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => {
      const c = document.createElement("canvas");
      c.width = c.height = 256;
      const s = Math.min(img.width, img.height);
      c.getContext("2d").drawImage(img, (img.width - s) / 2, (img.height - s) / 2, s, s, 0, 0, 256, 256);
      resolve(c.toDataURL("image/jpeg", 0.86));
      URL.revokeObjectURL(img.src);
    };
    img.onerror = () => reject(new Error("Não consegui abrir essa imagem."));
    img.src = URL.createObjectURL(file);
  });
}
