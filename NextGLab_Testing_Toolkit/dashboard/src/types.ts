export type TestCase = {
  id: string
  title: string
  category: string
  query: string
  steps: string[]
  tags: string[]
  status: string
  last_run: string | null
}
