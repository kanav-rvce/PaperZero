import { Link } from 'react-router-dom'
import { ShieldOff } from 'lucide-react'

export default function Unauthorized() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 p-6">
      <div className="card max-w-md p-8 text-center">
        <ShieldOff className="mx-auto h-10 w-10 text-rose-500" />
        <h1 className="mt-4 text-xl font-semibold">Access denied</h1>
        <p className="mt-2 text-sm text-slate-500">Your current role is not permitted to open this page. Authorisation is enforced by the API and by PostgreSQL itself - hiding a menu item is never the only control.</p>
        <Link to="/" className="btn-primary mt-6">Return to my workspace</Link>
      </div>
    </div>
  )
}
