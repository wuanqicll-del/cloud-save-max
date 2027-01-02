import { http } from '@/api/http'

export interface TaskTemplate {
  id: number
  name: string
  config: Record<string, any>
  created_at?: string
  updated_at?: string
}

export const templateCategories = ['电视剧', '综艺'] as const
export type TemplateCategory = typeof templateCategories[number]
export type TemplateDefaults = Record<TemplateCategory, number | null>

export async function fetchTaskTemplateOptions() {
  const { data } = await http.get<{ templates: TaskTemplate[]; defaults: TemplateDefaults }>('/task-templates/options')
  return data
}

export async function setTemplateDefault(category: TemplateCategory, templateId: number | null) {
  await http.patch('/task-templates/defaults', { category, template_id: templateId })
}

export async function createTaskTemplate(payload: { name: string; config: Record<string, any> }) {
  const { data } = await http.post<TaskTemplate>('/task-templates', payload)
  return data
}

export async function updateTaskTemplate(id: number, payload: { name?: string; config?: Record<string, any> }) {
  const { data } = await http.patch<TaskTemplate>(`/task-templates/${id}`, payload)
  return data
}

export async function deleteTaskTemplate(id: number) {
  const { data } = await http.delete(`/task-templates/${id}`)
  return data
}
