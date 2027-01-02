export type ConfigFieldItem = {
  key: string
  label?: string
  description?: string
  input_type?: 'text' | 'textarea' | 'password' | 'switch' | 'number'
  required?: boolean
  secret?: boolean
  placeholder?: string
  default?: any
}
