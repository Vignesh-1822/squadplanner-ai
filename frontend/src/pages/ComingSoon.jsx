import { useNavigate } from "react-router-dom"
import { Sparkles, ArrowLeft } from "lucide-react"
import MessageCard from "@/molecules/MessageCard"
import { primaryActionClass, secondaryActionClass } from "@/lib/messageActions"

/**
 * Where a nav link lands while its page is still being built, so a click always shows
 * something rather than a blank screen. The routes file says which links use it.
 */
const ComingSoon = ({ title }) => {
  const navigate = useNavigate()

  // A fresh tab opened straight on this URL has nothing to go back to; history.state.idx is
  // React Router's own position counter, 0 on the first entry it made.
  const canGoBack = (window.history.state?.idx ?? 0) > 0

  return (
    <MessageCard
      icon={Sparkles}
      eyebrow="Coming soon"
      title={title}
      actions={
        <>
          {canGoBack && (
            <button type="button" onClick={() => navigate(-1)} className={secondaryActionClass}>
              <ArrowLeft size={14} />
              Go back
            </button>
          )}
          <button type="button" onClick={() => navigate("/")} className={primaryActionClass}>
            Back to home
          </button>
        </>
      }
    >
      We&apos;re still building this page. Check back soon.
    </MessageCard>
  )
}

export default ComingSoon
