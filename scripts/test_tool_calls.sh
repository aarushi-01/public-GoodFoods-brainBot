#!/bin/bash
# Quick script to test tool calling via API endpoints

BASE_URL="http://localhost:8001"

echo "🔬 Testing Tool Calling via API"
echo "================================"
echo ""

# Test 1: Search restaurants
echo "Test 1: Search restaurants query"
echo "Query: 'Find restaurants in Pune for 2 people today at 7pm'"
curl -s -X POST "$BASE_URL/debug/brain" \
  -H "Content-Type: application/json" \
  -d '{"message": "Find restaurants in Pune for 2 people today at 7pm"}' \
  | python3.10 -m json.tool 2>/dev/null | grep -E "tool_used|tool_name|response" | head -5
echo ""

# Test 2: Create reservation
echo "Test 2: Create reservation query"
echo "Query: 'Book a table at branch 132 for 2 people today at 8pm. My phone is +919876543210'"
curl -s -X POST "$BASE_URL/debug/brain" \
  -H "Content-Type: application/json" \
  -d '{"message": "Book a table at branch 132 for 2 people today at 8pm. My phone is +919876543210"}' \
  | python3.10 -m json.tool 2>/dev/null | grep -E "tool_used|tool_name|response" | head -5
echo ""

# Test 3: Update preferences
echo "Test 3: Update user preferences"
echo "Query: 'I am vegetarian and prefer North Indian food. My phone is +919876543210'"
curl -s -X POST "$BASE_URL/debug/brain" \
  -H "Content-Type: application/json" \
  -d '{"message": "I am vegetarian and prefer North Indian food. My phone is +919876543210"}' \
  | python3.10 -m json.tool 2>/dev/null | grep -E "tool_used|tool_name|response" | head -5
echo ""

# Test 4: LLM Debug endpoint
echo "Test 4: LLM Debug - Raw output"
echo "Query: 'Find restaurants in Pune for 2 people'"
curl -s -X POST "$BASE_URL/debug/llm-debug" \
  -H "Content-Type: application/json" \
  -d '{"message": "Find restaurants in Pune for 2 people today at 7pm", "include_raw": true}' \
  | python3.10 -m json.tool 2>/dev/null | head -20
echo ""

echo "✅ Tests complete!"

