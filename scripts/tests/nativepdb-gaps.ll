; On Win64 the incoming value moves from RCX to RAX before the five nops.
; Each undef opens a one-byte gap in the same S_DEFRANGE_REGISTER record.
define i64 @main(i64 %x) !dbg !5 {
  #dbg_value(i64 %x, !9, !DIExpression(), !10)
  call void asm sideeffect "nop", ""(), !dbg !10
  #dbg_value(i64 undef, !9, !DIExpression(), !10)
  call void asm sideeffect "nop", ""(), !dbg !10
  #dbg_value(i64 %x, !9, !DIExpression(), !10)
  call void asm sideeffect "nop", ""(), !dbg !10
  #dbg_value(i64 undef, !9, !DIExpression(), !10)
  call void asm sideeffect "nop", ""(), !dbg !10
  #dbg_value(i64 %x, !9, !DIExpression(), !10)
  call void asm sideeffect "nop", ""(), !dbg !10
  ret i64 %x, !dbg !10
}

!llvm.dbg.cu = !{!0}
!llvm.module.flags = !{!1, !2}
!0 = distinct !DICompileUnit(language: DW_LANG_C, file: !3, producer: "Scoop", isOptimized: false, runtimeVersion: 0, emissionKind: FullDebug)
!1 = !{i32 2, !"CodeView", i32 1}
!2 = !{i32 2, !"Debug Info Version", i32 3}
!3 = !DIFile(filename: "probe.c", directory: "C:/")
!5 = distinct !DISubprogram(name: "main", scope: !3, file: !3, line: 1, type: !6, scopeLine: 1, spFlags: DISPFlagDefinition, unit: !0)
!6 = !DISubroutineType(types: !7)
!7 = !{!8, !8}
!8 = !DIBasicType(name: "long long", size: 64, encoding: DW_ATE_signed)
!9 = !DILocalVariable(name: "tracked", scope: !5, file: !3, line: 1, type: !8)
!10 = !DILocation(line: 1, column: 1, scope: !5)
