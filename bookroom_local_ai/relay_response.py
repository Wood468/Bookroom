"""Strict response boundary for the isolated Ollama relay.

Reject tool execution metadata and non-text model output before forwarding to clients.
"""


def validate_response(value):
    if not isinstance(value, dict):
        raise ValueError('invalid response')
    # No tool calls or arbitrary upstream metadata cross the relay boundary.
    if set(value) - {'model', 'created_at', 'message', 'done', 'done_reason', 'total_duration', 'load_duration', 'prompt_eval_count', 'prompt_eval_duration', 'eval_count', 'eval_duration'}:
        raise ValueError('unexpected response fields')
    message = value.get('message')
    if not isinstance(message, dict) or set(message) != {'role', 'content'}:
        raise ValueError('invalid message fields')
    if message.get('role') != 'assistant' or not isinstance(message.get('content'), str):
        raise ValueError('invalid assistant message')
    if len(message['content'].encode('utf-8')) > 120000:
        raise ValueError('oversized assistant message')
    if value.get('done') is not True:
        raise ValueError('incomplete upstream response')
    return {'message': {'role': 'assistant', 'content': message['content']}, 'done': True}
