#!/bin/bash
set -e

# Workaround for Swift 6.1 duplicate SwiftBridging module bug:
# /Library/Developer/CommandLineTools/usr/include/swift/ contains both
# module.modulemap and bridging.modulemap defining the same module.
# We use a VFS overlay to replace the duplicate with an empty file.
OVERLAY=/tmp/swiftbridging_fix.yaml
if [ -f /Library/Developer/CommandLineTools/usr/include/swift/module.modulemap ] && \
   [ -f /Library/Developer/CommandLineTools/usr/include/swift/bridging.modulemap ]; then
    touch /tmp/empty.modulemap
    cat > "$OVERLAY" << 'EOF'
{
  "version": 0,
  "case-sensitive": "false",
  "roots": [
    {
      "name": "/Library/Developer/CommandLineTools/usr/include/swift",
      "type": "directory",
      "contents": [
        {
          "name": "module.modulemap",
          "type": "file",
          "external-contents": "/tmp/empty.modulemap"
        }
      ]
    }
  ]
}
EOF
    VFS_FLAG="-vfsoverlay $OVERLAY"
    echo "Applying SwiftBridging modulemap workaround..."
else
    VFS_FLAG=""
fi

echo "Compiling liene_print..."
swiftc -o liene_print liene_print.swift -framework IOBluetooth -framework Foundation $VFS_FLAG
echo "Done! Run: ./liene_print --help"
