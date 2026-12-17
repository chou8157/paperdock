// JPG、PDF 已压缩。使用标准 ZIP 的 STORE 格式，逐个计算校验码，无需引入云端脚本。
const table = Uint32Array.from({length: 256}, (_, n) => {
  for (let i = 0; i < 8; i++) n = (n >>> 1) ^ (n & 1 ? 0xedb88320 : 0);
  return n;
});

function header(length) {
  const data = new DataView(new ArrayBuffer(length));
  return {
    data,
    short: (pos, value) => data.setUint16(pos, value, true),
    long: (pos, value) => data.setUint32(pos, value, true),
  };
}

export async function zip(files) {
  const now = new Date();
  const time = now.getHours() << 11 | now.getMinutes() << 5 | now.getSeconds() >> 1;
  const date = (now.getFullYear() - 1980) << 9 | (now.getMonth()+1) << 5 | now.getDate();
  const body = [], index = [];
  let offset = 0, size = 0;
  if (files.length > 65535 || files.reduce((sum, f) => sum + f.content.size + 2048, 0) >= 2 ** 32) {
    throw new Error('本批文件过大，请分批下载。');
  }
  for (const {name, content} of files) {
    const filename = new TextEncoder().encode(name);
    let crc = -1;
    for (const byte of new Uint8Array(await content.arrayBuffer())) {
      crc = table[(crc ^ byte) & 255] ^ (crc >>> 8);
    }
    const file = header(30), entry = header(46);
    file.long(0, 0x04034b50);
    file.short(4, 20);
    file.short(6, 0x800); // UTF-8
    file.short(10, time);
    file.short(12, date);
    file.long(14, ~crc);
    file.long(18, content.size);
    file.long(22, content.size);
    file.short(26, filename.length);
    entry.long(0, 0x02014b50);
    entry.short(4, 20);
    new Uint8Array(entry.data.buffer).set(new Uint8Array(file.data.buffer, 4), 6);
    entry.long(42, offset);
    body.push(file.data, filename, content);
    index.push(entry.data, filename);
    size += 46 + filename.length;
    offset += 30 + filename.length + content.size;
  }
  const end = header(22);
  end.long(0, 0x06054b50);
  end.short(8, files.length);
  end.short(10, files.length);
  end.long(12, size);
  end.long(16, offset);
  return new Blob([...body, ...index, end.data], {type: 'application/zip'});
}
