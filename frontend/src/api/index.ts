import type { ApiClient } from './client'
import { createHttpClient } from './http'
import { createMockClient, isMockScenario } from './mocks'

const scenario = import.meta.env.VITE_MOCK_SCENARIO

export const api: ApiClient = import.meta.env.VITE_USE_MOCK === 'true'
  ? createMockClient(isMockScenario(scenario) ? scenario : 'normal')
  : createHttpClient(import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1')

export { ApiError } from './client'
