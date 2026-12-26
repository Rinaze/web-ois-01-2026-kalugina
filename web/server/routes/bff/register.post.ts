export default defineEventHandler(async (event) => {
    const body = await readBody(event)

    const created = await callApi(event, '/api/auth/register', { method: 'POST', body })
    if (created.status !== 201) {
        setResponseStatus(event, created.status)
        return created.data
    }

    const login = await callApi(event, '/api/auth/login', {
        method: 'POST',
        body: { email: body.email, password: body.password },
    })
    if (login.status !== 201) {
        setResponseStatus(event, login.status)
        return login.data
    }

    setResponseStatus(event, 201)
    return login.data
})
