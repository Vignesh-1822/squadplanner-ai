import { useEffect } from "react"
import { useRouteError } from "react-router-dom"
import { TriangleAlert, RotateCw } from "lucide-react"
import MessageCard from "@/molecules/MessageCard"
import { primaryActionClass, secondaryActionClass } from "@/lib/messageActions"

/**
 * Shown when a page throws while rendering. It replaces React Router's default screen, which
 * shows a raw stack trace and suggests "providing your own ErrorBoundary".
 *
 * It renders outside every layout (the layout may be what broke), so it brings its own
 * background. Links are plain <a> tags so leaving does a full reload and clears the broken state.
 */
const RouteError = () => {
  const error = useRouteError()

  useEffect(() => {
    console.error("Page crashed:", error)
  }, [error])

  return (
    <div className="min-h-screen font-sans flex flex-col bg-[#f9f9f6]">
      <MessageCard
        icon={TriangleAlert}
        eyebrow="Something broke"
        title="This page hit an error"
        actions={
          <>
            <button type="button" onClick={() => window.location.reload()} className={secondaryActionClass}>
              <RotateCw size={14} />
              Try again
            </button>
            <a href="/" className={primaryActionClass}>
              Back to home
            </a>
          </>
        }
      >
        It&apos;s on our side, not yours. Trying again usually works.
        {/* Details only in development: in production they mean nothing to a user. */}
        {import.meta.env.DEV && error?.message && (
          <pre className="mt-5 text-left text-[11px] text-red-700 bg-red-50 rounded-xl p-3 overflow-auto max-h-40 whitespace-pre-wrap">
            {error.message}
          </pre>
        )}
      </MessageCard>
    </div>
  )
}

export default RouteError
