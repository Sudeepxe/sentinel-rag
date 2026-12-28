// BLAKE2b with an 8-byte digest, as in Python's hashlib.blake2b(text, digest_size=8).
// JavaScript has no 64-bit integers that are fast enough here, so each word is a pair
// of 32-bit halves: low at 2i, high at 2i + 1.

const IV = new Uint32Array([
  0xf3bcc908, 0x6a09e667, 0x84caa73b, 0xbb67ae85, 0xfe94f82b, 0x3c6ef372, 0x5f1d36f1, 0xa54ff53a,
  0xade682d1, 0x510e527f, 0x2b3e6c1f, 0x9b05688c, 0xfb41bd6b, 0x1f83d9ab, 0x137e2179, 0x5be0cd19,
]);
const SIGMA = [
  [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15],
  [14, 10, 4, 8, 9, 15, 13, 6, 1, 12, 0, 2, 11, 7, 5, 3],
  [11, 8, 12, 0, 5, 2, 15, 13, 10, 14, 3, 6, 7, 1, 9, 4],
  [7, 9, 3, 1, 13, 12, 11, 14, 2, 6, 5, 10, 4, 0, 15, 8],
  [9, 0, 5, 7, 2, 4, 10, 15, 14, 1, 11, 12, 6, 8, 3, 13],
  [2, 12, 6, 10, 0, 11, 8, 3, 4, 13, 7, 5, 15, 14, 1, 9],
  [12, 5, 1, 15, 14, 13, 4, 10, 0, 7, 6, 3, 9, 2, 8, 11],
  [13, 11, 7, 14, 12, 1, 3, 9, 5, 0, 15, 4, 8, 6, 2, 10],
  [6, 15, 14, 9, 11, 3, 0, 8, 12, 2, 13, 7, 1, 4, 10, 5],
  [10, 2, 8, 4, 7, 6, 1, 5, 15, 11, 9, 14, 3, 12, 13, 0],
];
const BLOCK = 128;
const encoder = new TextEncoder();
const v = new Uint32Array(32);
const m = new Uint32Array(32);

function add(a, low, high) {
  const sum = v[a] + low;
  v[a] = sum;
  v[a + 1] = v[a + 1] + high + (sum > 0xffffffff ? 1 : 0);
}

/** d = (d ^ a) rotated right by `bits`. */
function mix(d, a, bits) {
  const low = v[d] ^ v[a];
  const high = v[d + 1] ^ v[a + 1];
  if (bits === 32) {
    v[d] = high;
    v[d + 1] = low;
  } else if (bits === 63) {
    v[d] = (low << 1) | (high >>> 31);
    v[d + 1] = (high << 1) | (low >>> 31);
  } else {
    v[d] = (low >>> bits) | (high << (32 - bits));
    v[d + 1] = (high >>> bits) | (low << (32 - bits));
  }
}

function G(a, b, c, d, x, y) {
  [a, b, c, d, x, y] = [2 * a, 2 * b, 2 * c, 2 * d, 2 * x, 2 * y];
  add(a, v[b], v[b + 1]);
  add(a, m[x], m[x + 1]);
  mix(d, a, 32);
  add(c, v[d], v[d + 1]);
  mix(b, c, 24);
  add(a, v[b], v[b + 1]);
  add(a, m[y], m[y + 1]);
  mix(d, a, 16);
  add(c, v[d], v[d + 1]);
  mix(b, c, 63);
}

/** The digest's first 8 bytes as [low, high] halves of a little-endian word. */
export function blake2b64(text) {
  const bytes = encoder.encode(text);
  const h = IV.slice();
  h[0] ^= 0x01010008; // no key, 8-byte digest
  const blocks = Math.max(1, Math.ceil(bytes.length / BLOCK));
  const block = new Uint8Array(BLOCK);
  const words = new DataView(block.buffer);
  for (let n = 0; n < blocks; n++) {
    block.fill(0);
    block.set(bytes.subarray(n * BLOCK, (n + 1) * BLOCK));
    for (let i = 0; i < 32; i++) m[i] = words.getUint32(4 * i, true);
    v.set(h);
    v.set(IV, 16);
    v[24] ^= Math.min(bytes.length, (n + 1) * BLOCK);
    if (n === blocks - 1) {
      v[28] = ~v[28];
      v[29] = ~v[29];
    }
    for (let round = 0; round < 12; round++) {
      const s = SIGMA[round % 10];
      G(0, 4, 8, 12, s[0], s[1]);
      G(1, 5, 9, 13, s[2], s[3]);
      G(2, 6, 10, 14, s[4], s[5]);
      G(3, 7, 11, 15, s[6], s[7]);
      G(0, 5, 10, 15, s[8], s[9]);
      G(1, 6, 11, 12, s[10], s[11]);
      G(2, 7, 8, 13, s[12], s[13]);
      G(3, 4, 9, 14, s[14], s[15]);
    }
    for (let i = 0; i < 16; i++) h[i] ^= v[i] ^ v[i + 16];
  }
  return [h[0], h[1]];
}
