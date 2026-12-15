import { createServer } from 'vite'

let server
process.once('disconnect', async () => {
  try { await server?.close() } finally { process.exit(0) }
})
try {
  server = await createServer({server:{host:'127.0.0.1', port:5173, strictPort:true}})
  await server.listen()
  server.printUrls()
  process.send?.('listening')
} catch (error) {
  console.error(error)
  await server?.close()
  process.exit(1)
}
