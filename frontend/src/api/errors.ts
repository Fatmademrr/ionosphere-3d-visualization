/** Error with an HTTP-like status, from the REST API or the static data files. */
export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}
