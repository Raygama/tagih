import { useEffect, useState } from 'react'

export default function App() {
  const [status, setStatus] = useState('memeriksa…')

  useEffect(() => {
    fetch('/api/health')
      .then((res) => res.json())
      .then((body) => setStatus(body.status))
      .catch(() => setStatus('tidak terhubung'))
  }, [])

  return (
    <main>
      <h1>Tagih</h1>
      <p>Server: {status}</p>
    </main>
  )
}
