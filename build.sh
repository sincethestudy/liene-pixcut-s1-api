#!/bin/bash
set -e
echo "Compiling liene_print..."
swiftc -o liene_print liene_print.swift -framework IOBluetooth -framework Foundation
echo "Done! Run: ./liene_print --help"
