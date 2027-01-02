export type NotifyField = {
  key: string
  label?: string
  placeholder?: string
  input?: 'text' | 'textarea' | 'password' | 'switch' | 'number'
  rows?: number
}

export type NotifyChannel = {
  id: string
  title: string
  fields: NotifyField[]
  required_keys: string[]
  summary_keys: string[]
}

export type ChannelUpdate = {
  channel_id: string
  enabled: boolean
  config_patch: Record<string, any>
}

export const channels: NotifyChannel[] = [
  {
    id: 'bark',
    title: 'Bark',
    required_keys: ['BARK_PUSH'],
    summary_keys: ['BARK_PUSH', 'BARK_GROUP', 'BARK_SOUND'],
    fields: [
      { key: 'BARK_PUSH', label: 'BARK_PUSH', placeholder: 'https://api.day.app/xxx 或 设备码' },
      { key: 'BARK_ARCHIVE', label: 'BARK_ARCHIVE' },
      { key: 'BARK_GROUP', label: 'BARK_GROUP' },
      { key: 'BARK_SOUND', label: 'BARK_SOUND' },
      { key: 'BARK_ICON', label: 'BARK_ICON' },
      { key: 'BARK_LEVEL', label: 'BARK_LEVEL' },
      { key: 'BARK_URL', label: 'BARK_URL' },
    ],
  },
  {
    id: 'dingding',
    title: '钉钉机器人',
    required_keys: ['DD_BOT_TOKEN', 'DD_BOT_SECRET'],
    summary_keys: ['DD_BOT_TOKEN'],
    fields: [
      { key: 'DD_BOT_TOKEN', label: 'DD_BOT_TOKEN', input: 'password' },
      { key: 'DD_BOT_SECRET', label: 'DD_BOT_SECRET', input: 'password' },
    ],
  },
  {
    id: 'feishu',
    title: '飞书机器人',
    required_keys: ['FSKEY'],
    summary_keys: ['FSKEY'],
    fields: [{ key: 'FSKEY', label: 'FSKEY', input: 'password' }],
  },
  {
    id: 'gocqhttp',
    title: 'go-cqhttp',
    required_keys: ['GOBOT_URL', 'GOBOT_QQ'],
    summary_keys: ['GOBOT_URL', 'GOBOT_QQ'],
    fields: [
      { key: 'GOBOT_URL', label: 'GOBOT_URL', placeholder: 'http://127.0.0.1/send_private_msg 或 /send_group_msg' },
      { key: 'GOBOT_QQ', label: 'GOBOT_QQ', placeholder: 'user_id 或 group_id' },
      { key: 'GOBOT_TOKEN', label: 'GOBOT_TOKEN', input: 'password', placeholder: 'access_token（可选）' },
    ],
  },
  {
    id: 'gotify',
    title: 'Gotify',
    required_keys: ['GOTIFY_URL', 'GOTIFY_TOKEN'],
    summary_keys: ['GOTIFY_URL', 'GOTIFY_PRIORITY'],
    fields: [
      { key: 'GOTIFY_URL', label: 'GOTIFY_URL', placeholder: 'https://push.example.de:8080' },
      { key: 'GOTIFY_TOKEN', label: 'GOTIFY_TOKEN', input: 'password' },
      { key: 'GOTIFY_PRIORITY', label: 'GOTIFY_PRIORITY', input: 'number' },
    ],
  },
  {
    id: 'igot',
    title: 'iGot',
    required_keys: ['IGOT_PUSH_KEY'],
    summary_keys: ['IGOT_PUSH_KEY'],
    fields: [{ key: 'IGOT_PUSH_KEY', label: 'IGOT_PUSH_KEY', input: 'password' }],
  },
  {
    id: 'serverj',
    title: 'Server酱',
    required_keys: ['PUSH_KEY'],
    summary_keys: ['PUSH_KEY'],
    fields: [{ key: 'PUSH_KEY', label: 'PUSH_KEY', input: 'password' }],
  },
  {
    id: 'pushdeer',
    title: 'PushDeer',
    required_keys: ['DEER_KEY'],
    summary_keys: ['DEER_KEY', 'DEER_URL'],
    fields: [
      { key: 'DEER_KEY', label: 'DEER_KEY', input: 'password' },
      { key: 'DEER_URL', label: 'DEER_URL', placeholder: '默认 https://api2.pushdeer.com/message/push' },
    ],
  },
  {
    id: 'synology_chat',
    title: 'Synology Chat',
    required_keys: ['CHAT_URL', 'CHAT_TOKEN'],
    summary_keys: ['CHAT_URL'],
    fields: [
      { key: 'CHAT_URL', label: 'CHAT_URL' },
      { key: 'CHAT_TOKEN', label: 'CHAT_TOKEN', input: 'password' },
    ],
  },
  {
    id: 'pushplus',
    title: 'PushPlus',
    required_keys: ['PUSH_PLUS_TOKEN'],
    summary_keys: ['PUSH_PLUS_CHANNEL', 'PUSH_PLUS_TEMPLATE'],
    fields: [
      { key: 'PUSH_PLUS_TOKEN', label: 'PUSH_PLUS_TOKEN', input: 'password' },
      { key: 'PUSH_PLUS_USER', label: 'PUSH_PLUS_USER', placeholder: '群组编码（可选）' },
      { key: 'PUSH_PLUS_TEMPLATE', label: 'PUSH_PLUS_TEMPLATE', placeholder: 'html/txt/json/markdown/...' },
      { key: 'PUSH_PLUS_CHANNEL', label: 'PUSH_PLUS_CHANNEL', placeholder: 'wechat/webhook/cp/mail/...' },
      { key: 'PUSH_PLUS_WEBHOOK', label: 'PUSH_PLUS_WEBHOOK' },
      { key: 'PUSH_PLUS_CALLBACKURL', label: 'PUSH_PLUS_CALLBACKURL' },
      { key: 'PUSH_PLUS_TO', label: 'PUSH_PLUS_TO', placeholder: '好友令牌或企业微信用户ID（可选）' },
    ],
  },
  {
    id: 'weplus',
    title: '微加机器人',
    required_keys: ['WE_PLUS_BOT_TOKEN'],
    summary_keys: ['WE_PLUS_BOT_RECEIVER', 'WE_PLUS_BOT_VERSION'],
    fields: [
      { key: 'WE_PLUS_BOT_TOKEN', label: 'WE_PLUS_BOT_TOKEN', input: 'password' },
      { key: 'WE_PLUS_BOT_RECEIVER', label: 'WE_PLUS_BOT_RECEIVER' },
      { key: 'WE_PLUS_BOT_VERSION', label: 'WE_PLUS_BOT_VERSION', placeholder: 'pro/...' },
    ],
  },
  {
    id: 'qmsg',
    title: 'Qmsg 酱',
    required_keys: ['QMSG_KEY', 'QMSG_TYPE'],
    summary_keys: ['QMSG_TYPE'],
    fields: [
      { key: 'QMSG_TYPE', label: 'QMSG_TYPE', placeholder: 'send/...' },
      { key: 'QMSG_KEY', label: 'QMSG_KEY', input: 'password' },
    ],
  },
  {
    id: 'wecom_app',
    title: '企业微信应用消息',
    required_keys: ['QYWX_AM'],
    summary_keys: ['QYWX_AM', 'QYWX_ORIGIN'],
    fields: [
      { key: 'QYWX_ORIGIN', label: 'QYWX_ORIGIN', placeholder: '默认 https://qyapi.weixin.qq.com' },
      { key: 'QYWX_AM', label: 'QYWX_AM', placeholder: 'corpid,corpsecret,agentid,touser' },
    ],
  },
  {
    id: 'wecom_bot',
    title: '企业微信机器人',
    required_keys: ['QYWX_KEY'],
    summary_keys: ['QYWX_KEY'],
    fields: [{ key: 'QYWX_KEY', label: 'QYWX_KEY', input: 'password' }],
  },
  {
    id: 'telegram',
    title: 'Telegram',
    required_keys: ['TG_BOT_TOKEN', 'TG_USER_ID'],
    summary_keys: ['TG_USER_ID', 'TG_API_HOST'],
    fields: [
      { key: 'TG_BOT_TOKEN', label: 'TG_BOT_TOKEN', input: 'password' },
      { key: 'TG_USER_ID', label: 'TG_USER_ID' },
      { key: 'TG_API_HOST', label: 'TG_API_HOST', placeholder: '默认 https://api.telegram.org' },
      { key: 'TG_PROXY_HOST', label: 'TG_PROXY_HOST', placeholder: '代理 host（可选）' },
      { key: 'TG_PROXY_PORT', label: 'TG_PROXY_PORT', placeholder: '代理 port（可选）' },
      { key: 'TG_PROXY_AUTH', label: 'TG_PROXY_AUTH', placeholder: 'user:pass（可选）' },
    ],
  },
  {
    id: 'aibotk',
    title: '智能微秘书',
    required_keys: ['AIBOTK_KEY', 'AIBOTK_TYPE', 'AIBOTK_NAME'],
    summary_keys: ['AIBOTK_TYPE', 'AIBOTK_NAME'],
    fields: [
      { key: 'AIBOTK_KEY', label: 'AIBOTK_KEY', input: 'password' },
      { key: 'AIBOTK_TYPE', label: 'AIBOTK_TYPE', placeholder: 'room/contact' },
      { key: 'AIBOTK_NAME', label: 'AIBOTK_NAME', placeholder: '群名或好友昵称' },
    ],
  },
  {
    id: 'smtp',
    title: 'SMTP 邮件',
    required_keys: ['SMTP_SERVER', 'SMTP_SSL', 'SMTP_EMAIL', 'SMTP_PASSWORD', 'SMTP_NAME'],
    summary_keys: ['SMTP_SERVER', 'SMTP_EMAIL'],
    fields: [
      { key: 'SMTP_SERVER', label: 'SMTP_SERVER', placeholder: 'smtp.example.com:465' },
      { key: 'SMTP_SSL', label: 'SMTP_SSL', input: 'switch' },
      { key: 'SMTP_EMAIL', label: 'SMTP_EMAIL' },
      { key: 'SMTP_PASSWORD', label: 'SMTP_PASSWORD', input: 'password' },
      { key: 'SMTP_NAME', label: 'SMTP_NAME' },
      { key: 'SMTP_EMAIL_TO', label: 'SMTP_EMAIL_TO', placeholder: '多个用逗号分隔（可选）' },
      { key: 'SMTP_NAME_TO', label: 'SMTP_NAME_TO', placeholder: '多个用逗号分隔（可选）' },
    ],
  },
  {
    id: 'pushme',
    title: 'PushMe',
    required_keys: ['PUSHME_KEY'],
    summary_keys: ['PUSHME_URL'],
    fields: [
      { key: 'PUSHME_KEY', label: 'PUSHME_KEY', input: 'password' },
      { key: 'PUSHME_URL', label: 'PUSHME_URL' },
    ],
  },
  {
    id: 'chronocat',
    title: 'Chronocat',
    required_keys: ['CHRONOCAT_URL', 'CHRONOCAT_QQ', 'CHRONOCAT_TOKEN'],
    summary_keys: ['CHRONOCAT_URL', 'CHRONOCAT_QQ'],
    fields: [
      { key: 'CHRONOCAT_URL', label: 'CHRONOCAT_URL' },
      { key: 'CHRONOCAT_QQ', label: 'CHRONOCAT_QQ' },
      { key: 'CHRONOCAT_TOKEN', label: 'CHRONOCAT_TOKEN', input: 'password' },
    ],
  },
  {
    id: 'dodo',
    title: 'DoDo 机器人',
    required_keys: ['DODO_BOTTOKEN', 'DODO_BOTID', 'DODO_LANDSOURCEID', 'DODO_SOURCEID'],
    summary_keys: ['DODO_BOTID', 'DODO_SOURCEID'],
    fields: [
      { key: 'DODO_BOTTOKEN', label: 'DODO_BOTTOKEN', input: 'password' },
      { key: 'DODO_BOTID', label: 'DODO_BOTID' },
      { key: 'DODO_LANDSOURCEID', label: 'DODO_LANDSOURCEID' },
      { key: 'DODO_SOURCEID', label: 'DODO_SOURCEID' },
    ],
  },
  {
    id: 'webhook',
    title: '自定义 Webhook',
    required_keys: ['WEBHOOK_URL', 'WEBHOOK_METHOD'],
    summary_keys: ['WEBHOOK_METHOD', 'WEBHOOK_URL'],
    fields: [
      { key: 'WEBHOOK_URL', label: 'WEBHOOK_URL', placeholder: '必须包含 $title（可选 $content）' },
      { key: 'WEBHOOK_METHOD', label: 'WEBHOOK_METHOD', placeholder: 'POST / GET ...' },
      { key: 'WEBHOOK_HEADERS', label: 'WEBHOOK_HEADERS', input: 'textarea', rows: 3, placeholder: 'JSON 字符串' },
      { key: 'WEBHOOK_BODY', label: 'WEBHOOK_BODY', input: 'textarea', rows: 4, placeholder: '支持 $title / $content 替换' },
      { key: 'WEBHOOK_CONTENT_TYPE', label: 'WEBHOOK_CONTENT_TYPE', placeholder: 'application/json' },
    ],
  },
  {
    id: 'ntfy',
    title: 'Ntfy',
    required_keys: ['NTFY_TOPIC'],
    summary_keys: ['NTFY_URL', 'NTFY_TOPIC'],
    fields: [
      { key: 'NTFY_URL', label: 'NTFY_URL', placeholder: '默认 https://ntfy.sh' },
      { key: 'NTFY_TOPIC', label: 'NTFY_TOPIC' },
      { key: 'NTFY_PRIORITY', label: 'NTFY_PRIORITY' },
      { key: 'NTFY_TOKEN', label: 'NTFY_TOKEN', input: 'password' },
      { key: 'NTFY_USERNAME', label: 'NTFY_USERNAME' },
      { key: 'NTFY_PASSWORD', label: 'NTFY_PASSWORD', input: 'password' },
      { key: 'NTFY_ACTIONS', label: 'NTFY_ACTIONS', input: 'textarea', rows: 3, placeholder: 'actions（可选）' },
    ],
  },
  {
    id: 'wxpusher',
    title: 'WxPusher',
    required_keys: ['WXPUSHER_APP_TOKEN'],
    summary_keys: ['WXPUSHER_TOPIC_IDS', 'WXPUSHER_UIDS'],
    fields: [
      { key: 'WXPUSHER_APP_TOKEN', label: 'WXPUSHER_APP_TOKEN', input: 'password' },
      { key: 'WXPUSHER_TOPIC_IDS', label: 'WXPUSHER_TOPIC_IDS', placeholder: '多个用英文分号 ; 分隔' },
      { key: 'WXPUSHER_UIDS', label: 'WXPUSHER_UIDS', placeholder: '多个用英文分号 ; 分隔' },
    ],
  },
]
