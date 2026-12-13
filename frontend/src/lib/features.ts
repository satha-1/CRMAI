// Parts of the screens whose backend is not built yet. The mock API has all of them, so they stay on there.
// On the real API they are hidden and their requests are not sent. When a backend lands, set its flag to true.
import { USE_MOCK } from '@/api/client';

export const FEATURES = {
  calls: USE_MOCK, // no Sprint 2 ticket
  visits: USE_MOCK, // no Sprint 2 ticket
  leadAssignment: USE_MOCK, // POST /leads/assign: no Sprint 2 ticket
  contacts: USE_MOCK, // GET /customers/{id}/contacts is not in the API specification
  takeover: USE_MOCK, // CRM-44
  escalations: USE_MOCK, // no Sprint 2 ticket
  aiActions: USE_MOCK, // Sprint 3 (ai-service)
  notifications: USE_MOCK, // CRM-51, CRM-57
  leadStages: USE_MOCK, // crm-service has no site_visit or negotiation stage (CRM-34)
  analytics: USE_MOCK, // Sprint 5 (analytics-service)
};
