import axios from "axios"

const BASE_URL = import.meta.env.VITE_API_URL ?? ""

const client = axios.create({
  baseURL: BASE_URL,
  timeout: 600000,
  withCredentials: true,
})

let csrfToken = null

async function teacherPost(url, data = {}) {
  if (!csrfToken) csrfToken = (await client.get("/auth/csrf")).data.csrf_token
  return client.post(url, data, { headers: { "X-CSRF-Token": csrfToken } })
}

// Multi-file upload — sends all files in one FormData request
export async function uploadDocuments(files) {
  const formData = new FormData()
  for (const file of files) {
    formData.append("files", file)
  }
  const response = await client.post("/upload", formData, {
    headers: { "Content-Type": "multipart/form-data" },
  })
  return response.data // { results: [...] }
}

// Thin wrapper for single-file callers
export async function uploadDocument(file) {
  const data = await uploadDocuments([file])
  return data.results[0]
}

export async function generateQuiz(documentIds, nQuestions, mix, idempotencyKey) {
  const response = await client.post("/generation-jobs", {
    document_ids: documentIds,
    output_types: ["quiz"],
    n_questions: nQuestions,
    mix,
  }, { headers: { "Idempotency-Key": idempotencyKey || crypto.randomUUID() } })
  return response.data
}

export async function generateStudyNotes(documentIds, idempotencyKey) {
  return (await client.post("/generation-jobs", {
    document_ids: documentIds,
    output_types: ["notes"],
  }, { headers: { "Idempotency-Key": idempotencyKey || crypto.randomUUID() } })).data
}

export async function getGenerationJob(jobId) {
  return (await client.get(`/generation-jobs/${jobId}`)).data
}

export async function listGenerationJobs() {
  return (await client.get("/generation-jobs")).data
}

export async function retryGenerationJob(jobId) {
  return (await client.post(`/generation-jobs/${jobId}/retry`)).data
}

export async function getTeacherSession() {
  const session = (await client.get("/auth/me")).data
  if (!session.authenticated) csrfToken = null
  return session
}

export async function loginTeacher(username, password) {
  const result = (await teacherPost("/auth/login", { username, password })).data
  csrfToken = result.csrf_token
  return result
}

export async function logoutTeacher() {
  const result = (await teacherPost("/auth/logout")).data
  csrfToken = null
  return result
}

export async function getTeacherQueue() {
  return (await client.get("/teacher/review-queue")).data
}

export async function getTeacherDraft(draftId) {
  return (await client.get(`/teacher/drafts/${draftId}`)).data
}

export async function submitTeacherDecision(draftId, action, version, comment) {
  return (await teacherPost(`/teacher/drafts/${draftId}/decision`, { action, version, comment })).data
}

export async function retryTeacherFinalization(draftId) {
  return (await teacherPost(`/teacher/drafts/${draftId}/retry-finalization`)).data
}

export async function listStudyNotes() {
  return (await client.get("/notes")).data
}

export async function getStudyNotes(noteId) {
  return (await client.get(`/notes/${noteId}`)).data
}

export async function deleteStudyNotes(noteId) {
  return (await client.delete(`/notes/${noteId}`)).data
}

export async function gradeQuiz(testSetId, answers) {
  const response = await client.post("/grade", {
    test_set_id: testSetId,
    answers,
  })
  return response.data
}

export async function listDocuments() {
  const response = await client.get("/documents")
  return response.data
}

export async function getDocumentTestSets(documentId) {
  const response = await client.get(`/documents/${documentId}/test-sets`)
  return response.data
}

export async function getTestSetQuestions(testSetId) {
  const response = await client.get(`/test-sets/${testSetId}/questions`)
  return response.data
}

export async function getTestSet(testSetId) {
  const response = await client.get(`/test-sets/${testSetId}`)
  return response.data
}

export async function listQuizzes() {
  const response = await client.get("/quizzes")
  return response.data
}

export async function getQuiz(quizId) {
  const response = await client.get(`/quizzes/${quizId}`)
  return response.data
}

export async function renameQuiz(quizId, name) {
  const response = await client.patch(`/quizzes/${quizId}`, { name })
  return response.data
}

// ── Study mode — persistent chats ───────────────────────────────────────────

export async function createStudyChat(documentIds) {
  const r = await client.post("/study/chats", { document_ids: documentIds })
  return r.data  // { chat_id }
}

export async function sendStudyMessage(chatId, message, signal) {
  // Returns a raw fetch Response so the caller can read the SSE stream
  return fetch(`${BASE_URL}/study/chats/${chatId}/message`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message }),
    signal,
  })
}

export async function listStudyChats() {
  return (await client.get("/study/chats")).data
}

export async function getStudyChat(chatId) {
  return (await client.get(`/study/chats/${chatId}`)).data
}

export async function deleteStudyChat(chatId) {
  return (await client.delete(`/study/chats/${chatId}`)).data
}

export function getDocumentFileUrl(documentId) {
  return `${BASE_URL}/documents/${documentId}/file`
}
