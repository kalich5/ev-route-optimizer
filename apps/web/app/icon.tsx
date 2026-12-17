import { brandIcon } from "@/components/brandIcon";

// Served at /icon/<id>; app/manifest.ts points at these.
export function generateImageMetadata() {
  return [
    { id: "32", size: { width: 32, height: 32 }, contentType: "image/png" },
    { id: "192", size: { width: 192, height: 192 }, contentType: "image/png" },
    { id: "512", size: { width: 512, height: 512 }, contentType: "image/png" },
    { id: "maskable", size: { width: 512, height: 512 }, contentType: "image/png" },
  ];
}

export default async function Icon({ id }: { id: Promise<string | number> }) {
  const key = String(await id);
  if (key === "maskable") return brandIcon(512, 0.5);
  return brandIcon(Number(key), 0.7);
}
