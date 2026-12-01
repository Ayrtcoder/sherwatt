import interLicense from '@fontsource-variable/inter/LICENSE?url&no-inline'
import jakartaLicense from '@fontsource-variable/plus-jakarta-sans/LICENSE?url&no-inline'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import './index.css'

for (const href of [interLicense, jakartaLicense]) {
  const link = document.createElement('link')
  link.rel = 'license'
  link.href = href
  document.head.append(link)
}

const queryClient = new QueryClient()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
)
