import { useState } from "react"

/**
 * A profile photo that falls back to initials when there is none or it won't load. Google photo
 * links do stop working, and Google can refuse a request that names the page it came from, hence
 * the referrer policy.
 */
const UserAvatar = ({ src, initials, alt = "", className = "", fallbackClassName = "" }) => {
  // Remembers which link failed, not just that one did, so a new photo gets its own try.
  const [failedSrc, setFailedSrc] = useState(null)

  if (src && src !== failedSrc) {
    return (
      <img
        src={src}
        alt={alt}
        referrerPolicy="no-referrer"
        onError={() => setFailedSrc(src)}
        className={`object-cover ${className}`}
      />
    )
  }

  return <div className={`flex items-center justify-center ${className} ${fallbackClassName}`}>{initials}</div>
}

export default UserAvatar
