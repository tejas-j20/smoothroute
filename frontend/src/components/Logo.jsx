// The SmoothRoute mark: a jolt that dies away into a smooth line, above a road centre line.
// The same drawing is used for the browser tab icon (public/favicon.svg).
export default function Logo({ size = 30 }) {
  return (
    <svg className="logo" width={size} height={size} viewBox="0 0 512 512" aria-hidden="true">
      <rect width="512" height="512" rx="112" fill="#2A3034" />
      <path
        d="M44 296 L124 296 L172 92 L244 420 L304 208 L352 322 L396 294 L470 294"
        fill="none"
        stroke="#F2C200"
        strokeWidth="58"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M84 456 H428"
        fill="none"
        stroke="#E9ECE8"
        strokeWidth="30"
        strokeLinecap="round"
        strokeDasharray="72 56"
      />
    </svg>
  )
}
