import { BrowserRouter, Route, Routes } from 'react-router'
import { Toaster } from 'sonner'

import { Home } from '@/pages/Home'
import { SignInPage } from '@/pages/SignInPage'
import { TaskPage } from '@/pages/TaskPage'

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/t/:slug" element={<TaskPage />} />
        <Route path="/signin" element={<SignInPage />} />
        <Route path="*" element={<Home />} />
      </Routes>
      <Toaster
        position="bottom-center"
        toastOptions={{ style: { fontFamily: 'var(--font-sans)', borderRadius: 14, background: '#14213d', color: '#fff', border: 0 } }}
      />
    </BrowserRouter>
  )
}
