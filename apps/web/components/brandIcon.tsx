import { ImageResponse } from "next/og";

// Material "Bolt" glyph on the brand colour; rendered to PNG at build time (no binary assets).
const BOLT =
  "M11 21h-1l1-7H7.5c-.58 0-.57-.32-.38-.66.19-.34.05-.08.07-.12C8.48 10.94 10.42 7.54 13 3h1l-1 7h3.5c.49 0 .56.33.47.51l-.07.15C12.96 17.55 11 21 11 21z";

/** glyph = share of the canvas the bolt fills; maskable icons need it inside the 80% safe zone. */
export function brandIcon(size: number, glyph: number) {
  const g = Math.round(size * glyph);
  return new ImageResponse(
    <div
      style={{
        width: "100%",
        height: "100%",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        background: "#0E8A6A",
      }}
    >
      <svg width={g} height={g} viewBox="0 0 24 24" fill="#FFFFFF">
        <path d={BOLT} />
      </svg>
    </div>,
    { width: size, height: size },
  );
}
