// Reads a picture of a doctor's prescription pad, and finds the empty part where the prescription can go.

/** The picture at a size that prints sharply on A4 (200 dots per inch), on white. */
export async function readPad(file) {
  const b = await createImageBitmap(file), k = Math.min(1, 1654 / b.width, 2339 / b.height);
  const c = Object.assign(document.createElement('canvas'), { width: Math.max(1, Math.round(b.width * k)), height: Math.max(1, Math.round(b.height * k)) }), g = c.getContext('2d');
  g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height); g.drawImage(b, 0, 0, c.width, c.height);
  return c;
}

const CELL = 2, DOTS = 2;  // mm in one square, and dots in one mm

/** The largest empty rectangle on the page, as mm from each edge. A pale watermark counts as empty. */
export function findSpace(pic, [w, h]) {
  const fill = Math.abs(pic.width / pic.height / (w / h) - 1) < .06;  // the shape of the page, or only a part such as the heading
  const c = Object.assign(document.createElement('canvas'), { width: w * DOTS, height: h * DOTS }), g = c.getContext('2d', { willReadFrequently: true });
  g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height);
  const k = Math.min(c.width / pic.width, c.height / pic.height), pw = fill ? c.width : pic.width * k, ph = fill ? c.height : pic.height * k;
  g.imageSmoothingQuality = 'high'; g.drawImage(pic, (c.width - pw) / 2, 0, pw, ph);
  const px = g.getImageData(0, 0, c.width, c.height).data, paper = [0, 1, 2].map(i => { const all = []; for (let j = i; j < px.length; j += 4 * 7) all.push(px[j]); return all.sort((a, b) => a - b)[all.length >> 1]; });
  const cols = Math.floor(w / CELL), rows = Math.floor(h / CELL), side = CELL * DOTS;
  const inked = (x, y) => { let n = 0; for (let j = 0; j < side; j++) for (let i = 0; i < side; i++) { const at = ((y * side + j) * c.width + x * side + i) * 4; if ([0, 1, 2].some(q => Math.abs(px[at + q] - paper[q]) > 55)) n++; } return n > 1; };
  let best = { area: 0 }; const high = Array(cols).fill(0);
  for (let y = 0; y < rows; y++) {
    for (let x = 0; x < cols; x++) high[x] = inked(x, y) ? 0 : high[x] + 1;
    for (let x = 0; x < cols; x++) for (let low = high[x], r = x; r < cols && low; r++) {
      low = Math.min(low, high[r]); const area = low * (r - x + 1);
      if (area > best.area) best = { area, x, r: r + 1, y: y - low + 1, b: y + 1 };
    }
  }
  const found = best.area > cols * rows * .25 && (best.r - best.x) * CELL >= 90 && (best.b - best.y) * CELL >= 70;
  if (!found) return { found, fill, top: Math.round(h * .22), bottom: Math.round(h * .1), left: 12, right: 12 };
  const edge = (mm, least) => Math.max(least, Math.ceil(mm) + 3);
  return { found, fill, top: edge(best.y * CELL, 8), bottom: edge(h - best.b * CELL, 8), left: edge(best.x * CELL, 10), right: edge(w - best.r * CELL, 10) };
}
