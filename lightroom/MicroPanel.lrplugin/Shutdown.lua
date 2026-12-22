if MicroPanel then
  MicroPanel.running = false
  for _, name in ipairs { 'receiver', 'sender' } do
    if MicroPanel[ name ] then MicroPanel[ name ]:close() end
    MicroPanel[ name ] = nil
  end
end
