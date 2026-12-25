import type { components, operations } from './schema.d.ts'

type Schemas = components['schemas']

export type Loan = Schemas['Loan']
export type LoanPatch = Schemas['LoanPatch']
export type LedgerRow = Schemas['LedgerRow']
export type RowChange = Schemas['RowChange']
export type User = Schemas['User']
export type Session = Schemas['Session']
export type RunView = Schemas['RunView']
export type Resolution = Schemas['Resolution']
export type RowConflict = Schemas['RowConflict']
export type RoomEvent = Schemas['EventMessage']['event']
export type RoomMessage = operations['roomMessage']['responses'][200]['content']['application/json']

/** Everything the API can refuse with, told apart by `code`. */
export type Problem =
  | Schemas['NotSignedIn']
  | Schemas['NotAllowed']
  | Schemas['NotFound']
  | Schemas['InvalidInput']
  | Schemas['VersionConflict']
  | Schemas['StaleView']
  | Schemas['RunNotPaused']
  | Schemas['RunNotRunning']
  | Schemas['RewindConflict']
  | Schemas['QuotaExhausted']
  | Schemas['ServerBusy']
  | Schemas['ModelUnavailable']
