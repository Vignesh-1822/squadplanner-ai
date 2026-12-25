import { useLocation, useNavigate } from "react-router-dom"
import { MapPinOff } from "lucide-react"
import MessageCard from "@/molecules/MessageCard"
import { primaryActionClass } from "@/lib/messageActions"

/** Any address no route matches. Without it React Router renders nothing at all. */
const NotFound = () => {
  const navigate = useNavigate()
  const { pathname } = useLocation()

  return (
    <MessageCard
      icon={MapPinOff}
      eyebrow="404"
      title="This page doesn't exist"
      actions={
        <button type="button" onClick={() => navigate("/")} className={primaryActionClass}>
          Back to home
        </button>
      }
    >
      Nothing lives at <code className="font-mono text-slate-700 break-all">{pathname}</code>. The link
      may be mistyped or out of date.
    </MessageCard>
  )
}

export default NotFound
