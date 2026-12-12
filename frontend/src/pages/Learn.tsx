import Card from '../components/Card'
import { Explanation } from '../components/Term'
import { glossary } from '../lib/glossary'

export default function Learn() {
  return (
    <div className="p-8 max-w-3xl">
      <div className="mb-8">
        <h1 className="text-3xl font-bold text-gray-900">Learn</h1>
        <p className="text-gray-600 mt-2">The words this app uses, in plain English. General information, not financial advice.</p>
      </div>
      <div className="space-y-6">
        {Object.values(glossary).map(({ title, short, more }) => (
          <Card key={title} title={title}>
            <Explanation short={short} more={more} />
          </Card>
        ))}
      </div>
    </div>
  )
}
