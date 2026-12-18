import { BrowserRouter, Routes, Route, Link } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import Layout from './components/Layout'
import Dashboard from './pages/Dashboard'
import Portfolio from './pages/Portfolio'
import StockSearch from './pages/StockSearch'
import StockDetails from './pages/StockDetails'
import Alerts from './pages/Alerts'
import News from './pages/News'
import Aliases from './pages/Aliases'
import Watch from './pages/Watch'
import Settings from './pages/Settings'
import Learn from './pages/Learn'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      retry: 1,
      staleTime: 30000,
    },
  },
})

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<Layout />}>
            <Route index element={<Dashboard />} />
            <Route path="portfolio" element={<Portfolio />} />
            <Route path="search" element={<StockSearch />} />
            <Route path="stock/:symbol" element={<StockDetails />} />
            <Route path="alerts" element={<Alerts />} />
            <Route path="news" element={<News />} />
            <Route path="watch" element={<Watch />} />
            <Route path="aliases" element={<Aliases />} />
            <Route path="settings" element={<Settings />} />
            <Route path="learn" element={<Learn />} />
            <Route
              path="*"
              element={
                <div className="p-4 md:p-8">
                  <h1 className="text-3xl font-bold text-gray-900">Page not found</h1>
                  <Link to="/" className="mt-4 inline-block text-primary-600 hover:text-primary-700">
                    Go to the Dashboard
                  </Link>
                </div>
              }
            />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  )
}

export default App
