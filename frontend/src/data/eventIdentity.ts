const SHA256_INITIAL = [
  0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
  0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
] as const;

const SHA256_ROUND = [
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
] as const;

const rotateRight = (value: number, count: number): number =>
  (value >>> count) | (value << (32 - count));

/** Small synchronous SHA-256 implementation for validating stored event identities. */
const sha256 = (text: string): string => {
  const source = new TextEncoder().encode(text);
  const paddedLength = Math.ceil((source.length + 9) / 64) * 64;
  const padded = new Uint8Array(paddedLength);
  padded.set(source);
  padded[source.length] = 0x80;
  const view = new DataView(padded.buffer);
  const bitLength = source.length * 8;
  view.setUint32(paddedLength - 8, Math.floor(bitLength / 0x100000000), false);
  view.setUint32(paddedLength - 4, bitLength >>> 0, false);

  const hash: number[] = [...SHA256_INITIAL];
  const words = new Uint32Array(64);
  for (let offset = 0; offset < paddedLength; offset += 64) {
    for (let index = 0; index < 16; index += 1) {
      words[index] = view.getUint32(offset + index * 4, false);
    }
    for (let index = 16; index < 64; index += 1) {
      const before15 = words[index - 15];
      const before2 = words[index - 2];
      const sigma0 = rotateRight(before15, 7) ^ rotateRight(before15, 18) ^ (before15 >>> 3);
      const sigma1 = rotateRight(before2, 17) ^ rotateRight(before2, 19) ^ (before2 >>> 10);
      words[index] = (words[index - 16] + sigma0 + words[index - 7] + sigma1) >>> 0;
    }

    let [a, b, c, d, e, f, g, h] = hash;
    for (let index = 0; index < 64; index += 1) {
      const sum1 = rotateRight(e, 6) ^ rotateRight(e, 11) ^ rotateRight(e, 25);
      const choose = (e & f) ^ (~e & g);
      const temporary1 = (h + sum1 + choose + SHA256_ROUND[index] + words[index]) >>> 0;
      const sum0 = rotateRight(a, 2) ^ rotateRight(a, 13) ^ rotateRight(a, 22);
      const majority = (a & b) ^ (a & c) ^ (b & c);
      const temporary2 = (sum0 + majority) >>> 0;
      h = g;
      g = f;
      f = e;
      e = (d + temporary1) >>> 0;
      d = c;
      c = b;
      b = a;
      a = (temporary1 + temporary2) >>> 0;
    }
    hash[0] = (hash[0] + a) >>> 0;
    hash[1] = (hash[1] + b) >>> 0;
    hash[2] = (hash[2] + c) >>> 0;
    hash[3] = (hash[3] + d) >>> 0;
    hash[4] = (hash[4] + e) >>> 0;
    hash[5] = (hash[5] + f) >>> 0;
    hash[6] = (hash[6] + g) >>> 0;
    hash[7] = (hash[7] + h) >>> 0;
  }
  return hash.map((value) => value.toString(16).padStart(8, "0")).join("");
};

const pythonFloatToken = (value: number): string => {
  const normalized = Object.is(value, -0) ? 0 : value;
  if (!Number.isFinite(normalized)) throw new Error("nonfinite floats cannot be canonically serialized");
  const [mantissa, exponentText] = Math.abs(normalized).toExponential(16).split("e");
  const exponent = Number(exponentText);
  const digits = mantissa.replace(".", "").replace(/0+$/, "") || "0";
  const sign = normalized < 0 ? "-" : "";
  if (exponent >= -4 && exponent < 17) {
    const decimalPosition = exponent + 1;
    if (decimalPosition <= 0) return `${sign}0.${"0".repeat(-decimalPosition)}${digits}`;
    if (decimalPosition >= digits.length) return `${sign}${digits}${"0".repeat(decimalPosition - digits.length)}`;
    return `${sign}${digits.slice(0, decimalPosition)}.${digits.slice(decimalPosition)}`;
  }
  const renderedMantissa = digits.length === 1 ? digits : `${digits[0]}.${digits.slice(1)}`;
  const renderedExponent = `${exponent < 0 ? "-" : "+"}${Math.abs(exponent).toString().padStart(2, "0")}`;
  return `${sign}${renderedMantissa}e${renderedExponent}`;
};

const FLOAT_FIELDS = new Set([
  "additional_clearance_m",
  "breadth_weight",
  "evidence_weight",
  "impact_weight",
  "interaction_weight",
  "normalized_uncertainty",
  "perpendicular_penalty",
  "recorded_wall_time_s",
  "replay_speed",
  "runtime_s",
  "score",
  "target_wall_time_s",
  "uncertainty_penalty",
  "visual_weight",
]);

const FLOAT_OBJECT_FIELDS = new Set(["benefit_values", "score_components"]);

const canonicalJson = (value: unknown, key?: string, quantity = false): string => {
  if (value === null) return "null";
  if (typeof value === "string" || typeof value === "boolean") return JSON.stringify(value);
  if (typeof value === "number") {
    const isFloat = !Number.isInteger(value) || quantity || (key !== undefined && FLOAT_FIELDS.has(key));
    return isFloat
      ? `{"__float__":${JSON.stringify(pythonFloatToken(value))}}`
      : String(value);
  }
  if (Array.isArray(value)) {
    const floatItems = key === "preference_factors";
    return `[${value.map((item) => canonicalJson(item, key, floatItems)).join(",")}]`;
  }
  if (typeof value === "object" && value !== undefined) {
    const record = value as Record<string, unknown>;
    const isQuantity = typeof record.unit === "string" && Object.hasOwn(record, "value");
    const floatChildren = key !== undefined && FLOAT_OBJECT_FIELDS.has(key);
    return `{${Object.keys(record).sort().map((itemKey) =>
      `${JSON.stringify(itemKey)}:${canonicalJson(record[itemKey], itemKey, floatChildren || (isQuantity && itemKey === "value"))}`
    ).join(",")}}`;
  }
  throw new Error(`unsupported canonical event value: ${typeof value}`);
};

const canonicalTimestamp = (timestamp: string): string | undefined => {
  const match = timestamp.match(
    /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}:\d{2})(?:\.(\d{1,6}))?(Z|[+-]\d{2}:\d{2})$/,
  );
  if (!match || !Number.isFinite(Date.parse(timestamp))) return undefined;
  const fraction = match[3]?.padEnd(6, "0");
  const normalizedFraction = fraction && fraction !== "000000" ? `.${fraction}` : "";
  const timezone = match[4] === "Z" ? "+00:00" : match[4];
  return `${match[1]}T${match[2]}${normalizedFraction}${timezone}`;
};

export interface EventIdentityInput {
  sequence: number;
  type: string;
  timestamp: string;
  candidate_id?: string;
  payload: Record<string, unknown>;
}

export const hasExplicitEventTimezone = (timestamp: string): boolean =>
  canonicalTimestamp(timestamp) !== undefined;

export const canonicalEventId = (event: EventIdentityInput): string | undefined => {
  const timestamp = canonicalTimestamp(event.timestamp);
  if (!timestamp) return undefined;
  const canonical = canonicalJson({
    sequence: event.sequence,
    type: event.type,
    timestamp,
    candidate_id: event.candidate_id ?? null,
    payload: event.payload,
  });
  return `event:${sha256(canonical)}`;
};

export const canonicalProjectionHash = (value: unknown, prefix: string): string =>
  `${prefix}:${sha256(canonicalJson(value))}`;
