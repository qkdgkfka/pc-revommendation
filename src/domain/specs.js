// The technical data of a product, as far as its shop states it: missing information stays "unknown".
const COLORS = [
  ["White", /white|화이트|흰색/i],
  ["Black", /black|블랙|검정/i],
  ["Silver", /silver|실버|은색/i],
  ["Red", /red|레드|빨강/i],
];
const LIGHTING = /\b(?:A?RGB|LED)\b|LED\s*[:：]?\s*(?:포함|지원)/i;
const NO_LIGHTING =
  /(?:LED|RGB)\s*[:：]?\s*(?:미포함|없음|미지원|no|none)|non[- ]?rgb|no[- ]?led/i;
const STORAGE_INTERFACES = [
  ["SATA", /\bSATA(?:[1236]|\b)/i],
  ["NVMe", /NVMe|PCI[- ]?e/i],
];
const STORAGE_FORMS = [
  ["M.2", /M[.]?2\b/i],
  ["2.5-inch", /2[.]5\s*(?:인치|inch|["”])|\b2[.]5\b/i],
  ["U.2", /\bU[.]2\b/i],
  ["AIC", /\b(?:AIC|HHHL)\b/i],
];
const READ_SPEED =
  /(?:순차\s*읽기|sequential\s*read|읽기|read)\s*(?:속도)?\s*[:：]?\s*(?:최대|up to)?\s*([\d,.]+)\s*(GB\/s|MB\/s)/i;
const WRITE_SPEED =
  /(?:순차\s*쓰기|sequential\s*write|쓰기|write)\s*(?:속도)?\s*[:：]?\s*(?:최대|up to)?\s*([\d,.]+)\s*(GB\/s|MB\/s)/i;
const POWER_RATINGS = [
  ["Titanium", /titanium|티타늄/i],
  ["Platinum", /platinum|플래티넘|플래티늄/i],
  ["Gold", /gold|골드/i],
  ["Silver", /silver|실버/i],
  ["Bronze", /bronze|브론즈/i],
  ["Standard", /standard|스탠다드|스탠더드|white/i],
];
const POWER_CABLES = [
  ["Semi", /semi|세미/i],
  ["Fixed", /non[- ]?modular|고정|일체형/i],
  ["Full", /full|풀모듈러|풀 모듈러/i],
];
const POWER_FORMS = [
  ["SFX-L", /SFX[- ]?L/i],
  ["SFX", /\bSFX\b/i],
  ["TFX", /\bTFX\b/i],
  ["ATX", /\bATX/i],
];

const firstMatch = (text, patterns) =>
  patterns.find(([, pattern]) => pattern.test(text))?.[0] || "unknown";

function positive(value) {
  const number = Number(String(value ?? "").replaceAll(",", ""));
  return Number.isFinite(number) && number > 0 ? number : null;
}

function normalizeCpuSocket(value) {
  const raw = String(value ?? "")
    .trim()
    .toUpperCase()
    .replace(/^(?:CPU\s*)?(?:SOCKET|소켓)\s*[:：]?\s*/, "")
    .replace(/[ -]/g, "");
  const key = /^\d{3,4}$/.test(raw) ? `LGA${raw}` : raw;
  return /^(?:(?:LGA|BGA)\d{3,4}|(?:AM|FM)\d\+?|S?TRX?\d|SP\d)$/.test(key)
    ? key
    : "";
}

function socketIn(text) {
  const match =
    text.match(
      /(?:소켓\s*|socket\s*|\b)(LGA[ -]*\d{3,4}|AM[345]\+?|FM[12]\+?|s?TR[45X]+|sTRX4|sTR5|SP[35])(?![a-z0-9])/i,
    ) || text.match(/소켓\s*(\d{3,4})/i);
  return normalizeCpuSocket(match?.[1]);
}

function memoryTypesOf(part, text) {
  const named = (text.match(/\bDDR\s*[345]\b/gi) || []).map((type) =>
    type.replace(/\s/g, "").toUpperCase(),
  );
  if (named.length) return [...new Set(named)];
  const stated = String(part.ram_type || part.type || "").toUpperCase();
  return /^DDR[345]$/.test(stated) ? [stated] : [];
}

function platformSpecs({ part, name, spec, text }) {
  // Explicit detailed specifications can correct stale imported metadata.
  // Structured fields take precedence over words in a marketing title.
  const socket =
    socketIn(spec) ||
    normalizeCpuSocket(part.socket || part.cpu_socket) ||
    socketIn(name) ||
    "unknown";
  return { socket, memoryTypes: memoryTypesOf(part, text) };
}

function lighting(stated, text) {
  const word = typeof stated === "string" ? stated : "";
  if (
    stated === false ||
    /^(?:no|none|false|없음|미포함)$/i.test(word) ||
    NO_LIGHTING.test(text)
  )
    return "no";
  return stated === true ||
    /^(?:yes|true)$/i.test(word) ||
    LIGHTING.test(`${word} ${text}`)
    ? "yes"
    : "unknown";
}

function memorySpecs({ part, name, spec, text }) {
  const color = spec.match(/(?:방열판\s*)?색상\s*:\s*([^/]+)/i)?.[1] || "";
  return {
    color: firstMatch(`${part.color || ""} ${name} ${color}`, COLORS),
    led: lighting(part.led ?? part.rgb, text),
  };
}

function transferSpeed(stated, text, pattern) {
  const [, amount, unit] = text.match(pattern) || [];
  const listed = amount && positive(amount) * (/^GB/i.test(unit) ? 1000 : 1);
  return positive(stated) || (listed ?? null);
}

function storageSpecs({ part, text }) {
  const all = `${part.interface || ""} ${part.form_factor || ""} ${text}`;
  return {
    interface: firstMatch(all, STORAGE_INTERFACES),
    formFactor: firstMatch(all, STORAGE_FORMS),
    pcie: all.match(/PCI[- ]?e\s*(?:Gen\s*)?([345])[.]?0?/i)?.[1] || "unknown",
    readSpeed: transferSpeed(part.read_speed, text, READ_SPEED),
    writeSpeed: transferSpeed(part.write_speed, text, WRITE_SPEED),
  };
}

function powerSpecs({ part, name, spec, text }) {
  const certificate = /80\s*(?:PLUS|\+)\s*([^/]+)/i;
  return {
    rating: firstMatch(
      spec.match(certificate)?.[1] ||
        name.match(certificate)?.[1] ||
        part.rating ||
        part.efficiency ||
        // Cybenetics ETA/LAMBDA grades are a separate certification system.
        (/ETA|LAMBDA|cybenetics/i.test(name) ? "" : name),
      POWER_RATINGS,
    ),
    modular: firstMatch(`${part.modular || ""} ${text}`, POWER_CABLES),
    atx:
      String(part.atx_version || "").match(/^(3[.][01]|2[.]\d+)$/)?.[1] ||
      text.match(/ATX\s*(3[.][01]|2[.]\d+)\b/i)?.[1] ||
      "unknown",
    formFactor: firstMatch(text, POWER_FORMS),
    watt:
      positive(name.match(/\b(\d{3,4})\s*W\b/i)?.[1]) ||
      positive(spec.match(/정격\s*출력\s*[:：]?\s*(\d{3,4})\s*W/i)?.[1]) ||
      // The end of a range such as 800~1199W is a search filter, not an output.
      positive(spec.match(/(?:^|[^\d\s~∼～-])\s*(\d{3,4})\s*W\b/i)?.[1]) ||
      positive(part.watt),
  };
}

function serverSpecs(specs) {
  const nvme =
    specs.protocol?.startsWith("NVMe") || specs.interface?.startsWith("PCIe");
  const sata = specs.interface?.startsWith("SATA");
  return {
    socket: specs.socket || "unknown",
    memoryTypes: specs.memory_type || [],
    color: specs.color || "unknown",
    led: specs.led || "unknown",
    interface: nvme ? "NVMe" : sata ? "SATA" : "unknown",
    formFactor: specs.form_factor?.startsWith("M.2")
      ? "M.2"
      : specs.form_factor || "unknown",
    pcie: specs.interface?.match(/PCIe ([345])/)?.[1] || "unknown",
    readSpeed: Number(specs.read_speed) || null,
    writeSpeed: Number(specs.write_speed) || null,
    rating: specs.rating || "unknown",
    modular: specs.modular || "unknown",
    atx: specs.atx_version || "unknown",
    watt: Number(specs.watt) || null,
  };
}

const READERS = { ram: memorySpecs, storage: storageSpecs, psu: powerSpecs };

export function builderSpecs(part, type) {
  // Server specs are canonical for API products. The readers above support the
  // small offline reference catalog and old locally saved builds only.
  if (part.specs) return serverSpecs(part.specs);
  const name = String(part.product_name || part.name || "");
  const spec = String(part.spec_text || "");
  const listing = { part, name, spec, text: `${name} / ${spec}` };
  return { ...platformSpecs(listing), ...READERS[type]?.(listing) };
}

// A tri-state check, plus an incomplete state until both parts are selected.
// Socket compatibility is separate from BIOS support and other component checks.
export function socketCompatibility(cpu, motherboard) {
  const cpuSocket = cpu ? builderSpecs(cpu, "cpu").socket : "unknown";
  const motherboardSocket = motherboard
    ? builderSpecs(motherboard, "mb").socket
    : "unknown";
  let status = cpuSocket === motherboardSocket ? "compatible" : "incompatible";
  if ([cpuSocket, motherboardSocket].includes("unknown")) status = "unknown";
  if (!cpu || !motherboard) status = "incomplete";
  return { status, cpuSocket, motherboardSocket };
}
