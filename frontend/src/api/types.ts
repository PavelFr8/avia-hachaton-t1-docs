// Типы API — только из сгенерированной схемы (npm run gen:api).
import type { components } from './schema'

type Schemas = components['schemas']

export type Document = Schemas['Document']
export type DocumentPatch = Schemas['DocumentPatch']
export type DocType = Schemas['DocType']
export type Claim = Schemas['Claim']
export type Span = Schemas['Span']
export type Finding = Schemas['Finding']
export type RequirementGroup = Schemas['RequirementGroup']
export type Decision = Schemas['Decision']
export type DecisionIn = Schemas['DecisionIn']
export type AnalysisRun = Schemas['AnalysisRun']
export type AnalysisRequest = Schemas['AnalysisRequest']
export type AdminMetrics = Schemas['AdminMetrics']
export type DraftResult = Schemas['DraftResult']
export type DocumentText = Schemas['DocumentText']
export type HelpTopic = Schemas['HelpTopic']
export type HelpTurn = Schemas['HelpTurn']
export type HelpQuestion = Schemas['HelpQuestion']
export type HelpAnswer = Schemas['HelpAnswer']
export type Verdict = Schemas['Verdict']
export type Health = Schemas['Health']
export type TraceStep = Schemas['TraceStep']
export type FindingFilters = Partial<
  Pick<Finding, 'verdict' | 'type' | 'severity'> & { doc_id: string }
>
